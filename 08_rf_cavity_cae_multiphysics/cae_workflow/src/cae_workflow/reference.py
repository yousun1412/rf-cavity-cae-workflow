from __future__ import annotations

import csv
import math
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from .config import Quantity, WorkflowConfig


_HCONV_AUDIT = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\[W/\(m\^2\*K\)\]$")


def _effective_hconv_matches(raw: str, expected: float) -> bool:
    match = _HCONV_AUDIT.fullmatch(raw)
    if match is None:
        return False
    value = float(match.group(1))
    return math.isfinite(value) and math.isclose(value, expected, rel_tol=1e-12, abs_tol=1e-9)


@dataclass(frozen=True)
class GateResult:
    name: str
    passed: bool
    severity: str
    actual: str
    expected: str


@dataclass(frozen=True)
class BaselineMetrics:
    iteration: int
    max_temperature_k: float
    max_delta_temperature_k: float
    max_displacement_m: float
    max_displacement_um: float
    hot_frequency_hz: float
    cold_frequency_hz: float
    detuning_hz: float
    detuning_khz: float
    mode_correlation: float
    power_balance_relative_error: float
    qsh_total: float
    consecutive_passes: int

    def to_dict(self) -> dict[str, float | int]:
        return asdict(self)


@dataclass(frozen=True)
class ValidationSummary:
    metrics: BaselineMetrics
    physics_gates: tuple[GateResult, ...]
    regression_gates: tuple[GateResult, ...]

    @property
    def physics_passed(self) -> bool:
        return all(gate.passed for gate in self.physics_gates)

    @property
    def regression_passed(self) -> bool | None:
        """Return None when this condition has no internal regression baseline."""
        if not self.regression_gates:
            return None
        return all(gate.passed for gate in self.regression_gates)

    @property
    def regression_available(self) -> bool:
        return bool(self.regression_gates)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _finite(value: float) -> bool:
    return math.isfinite(value)


def _summary_frequency(rows: Iterable[dict[str, str]], case: str) -> float:
    for row in rows:
        if row["record_type"] == "qsh_summary" and row["case"] == case:
            for field in row.values():
                if field and field.startswith("frequency_Hz="):
                    return float(field.split("=", 1)[1])
    raise ValueError(f"qsh audit缺少case={case!r}的frequency_Hz")


def _quantity(metric: str, raw: str) -> Quantity:
    units = {
        "temperature": {"K"},
        "displacement": {"um"},
        "detuning": {"kHz"},
    }
    return Quantity.parse(raw, units[metric])


def validate_baseline_outputs(
    config: WorkflowConfig,
    iteration_csv: Path,
    mapping_csv: Path,
    qsh_csv: Path,
    parameter_audit_csv: Path | None = None,
) -> ValidationSummary:
    iterations = _read_csv(iteration_csv)
    mappings = _read_csv(mapping_csv)
    qsh_rows = _read_csv(qsh_csv)
    if not iterations:
        raise ValueError("iteration_status.csv为空")

    last = iterations[-1]
    iteration = int(last["iteration"])
    hot_frequency = float(last["frequency_Hz"])
    max_temperature = float(last["Tmax_K"])
    displacement = float(last["max_displacement_m"])
    cold_frequency = _summary_frequency(qsh_rows, "initial")
    detuning_hz = hot_frequency - cold_frequency
    metrics = BaselineMetrics(
        iteration=iteration,
        max_temperature_k=max_temperature,
        max_delta_temperature_k=max_temperature - 293.15,
        max_displacement_m=displacement,
        max_displacement_um=displacement * 1e6,
        hot_frequency_hz=hot_frequency,
        cold_frequency_hz=cold_frequency,
        detuning_hz=detuning_hz,
        detuning_khz=detuning_hz / 1000,
        mode_correlation=float(last["mode_correlation"]),
        power_balance_relative_error=float(last["power_balance_relative_error"]),
        qsh_total=float(last["Qsh_total"]),
        consecutive_passes=int(last["consecutive_passes"]),
    )

    final_iteration_mappings = [
        row for row in mappings if int(row["iteration"]) == iteration
    ]
    rf_boundaries = {row["rf_boundary"] for row in final_iteration_mappings}
    thermal_boundaries = {row["thermal_boundary"] for row in final_iteration_mappings}
    fraction_sum = sum(float(row["fraction"]) for row in final_iteration_mappings)
    power_sum = sum(float(row["power_W"]) for row in final_iteration_mappings)

    v = config.validation
    physics = (
        GateResult(
            "finite_metrics",
            all(
                _finite(value)
                for value in (
                    metrics.max_temperature_k,
                    metrics.max_displacement_m,
                    metrics.hot_frequency_hz,
                    metrics.cold_frequency_hz,
                    metrics.qsh_total,
                )
            ),
            "ERROR",
            "finite" if all(_finite(value) for value in metrics.to_dict().values()) else "non-finite",
            "all key metrics finite",
        ),
        GateResult(
            "segment_count",
            len(final_iteration_mappings) == 26,
            "ERROR",
            str(len(final_iteration_mappings)),
            "26",
        ),
        GateResult(
            "unique_boundary_mapping",
            len(rf_boundaries) == 26 and len(thermal_boundaries) == 26,
            "ERROR",
            f"RF={len(rf_boundaries)}, thermal={len(thermal_boundaries)}",
            "RF=26, thermal=26",
        ),
        GateResult(
            "loss_fraction_sum",
            abs(fraction_sum - 1.0) <= 1e-10,
            "ERROR",
            f"{fraction_sum:.16g}",
            "1 ± 1e-10",
        ),
        GateResult(
            "mapped_power",
            abs(power_sum - config.total_power_w) <= 1e-8,
            "ERROR",
            f"{power_sum:.16g} W",
            f"{config.total_power_w:.16g} W ± 1e-8 W",
        ),
        GateResult(
            "mode_correlation",
            metrics.mode_correlation >= v.mode_correlation_min,
            "ERROR",
            f"{metrics.mode_correlation:.16g}",
            f">= {v.mode_correlation_min}",
        ),
        GateResult(
            "thermal_balance",
            abs(metrics.power_balance_relative_error)
            <= v.thermal_balance_error_max,
            "ERROR",
            f"{metrics.power_balance_relative_error:.3e}",
            f"<= {v.thermal_balance_error_max:.3e}",
        ),
        GateResult(
            "qsh_total",
            _finite(metrics.qsh_total) and abs(metrics.qsh_total) > 1e-30,
            "ERROR",
            f"{metrics.qsh_total:.16g}",
            "finite and nonzero",
        ),
        GateResult(
            "outer_loop_convergence",
            last["status"] == "pass"
            and last["convergence_gate"].lower() == "true"
            and metrics.consecutive_passes >= v.required_consecutive_passes
            and iteration <= config.parameters.max_outer_iterations,
            "ERROR",
            (
                f"iteration={iteration}, status={last['status']}, "
                f"passes={metrics.consecutive_passes}"
            ),
            (
                f"pass by iteration {config.parameters.max_outer_iterations}, "
                f"{v.required_consecutive_passes} consecutive passes"
            ),
        ),
    )

    if config.workflow_mode == "m3_parameterized":
        if parameter_audit_csv is None or not parameter_audit_csv.is_file():
            raise ValueError("M3 parameter audit CSV is missing")
        audit_rows = _read_csv(parameter_audit_csv)
        required_fields = {"record_type", "iteration", "requested_power_W", "requested_h_W_m2K", "effective_hconv", "conv_tag", "conv_type", "conv_active", "selection_count", "selection", "mapped_power_W", "PIN_W", "POUT_W", "balance", "zero_smoke_max_displacement_m", "status"}
        expected_selection = "2|6|7|8|9|10|13|14|17|18|21|22|25|26|29|30|35|36|39|40|43|44|49|50|51|52|53|54"
        audit_ok = bool(audit_rows) and all(None not in row and required_fields <= set(row) for row in audit_rows)
        by_iteration: dict[int, dict[str, dict[str, str]]] = {}
        for row in audit_rows:
            if not audit_ok:
                break
            try:
                number = int(row["iteration"])
                kind = row["record_type"]
                if number < 1 or number > iteration or kind not in {"pre_solve", "iteration"} or kind in by_iteration.setdefault(number, {}):
                    audit_ok = False
                    break
                by_iteration[number][kind] = row
            except (KeyError, ValueError):
                audit_ok = False
                break
        if audit_ok and set(by_iteration) != set(range(1, iteration + 1)):
            audit_ok = False
        for number in range(1, iteration + 1):
            if not audit_ok:
                break
            if set(by_iteration[number]) != {"pre_solve", "iteration"}:
                audit_ok = False
                break
            for kind, row in by_iteration[number].items():
                try:
                    common = abs(float(row["requested_power_W"]) - config.total_power_w) <= 1e-12 and abs(float(row["requested_h_W_m2K"]) - config.hconv_w_m2k) <= 1e-12 and _effective_hconv_matches(row["effective_hconv"], config.hconv_w_m2k) and row["conv_tag"] == "conv" and row["conv_type"] == "HeatFluxBoundary" and row["conv_active"] == "true" and row["selection_count"] == "28" and row["selection"] == expected_selection and row["status"] == "PASS"
                    details = True if kind == "pre_solve" else abs(float(row["mapped_power_W"]) - config.total_power_w) <= 1e-8 and _finite(float(row["PIN_W"])) and _finite(float(row["POUT_W"])) and abs(float(row["balance"])) <= config.validation.thermal_balance_error_max and abs(float(row["zero_smoke_max_displacement_m"])) <= 1e-12
                    if not (common and details):
                        audit_ok = False
                except (KeyError, ValueError):
                    audit_ok = False
        physics += (GateResult("m3_parameter_audit", audit_ok, "ERROR", "PASS" if audit_ok else "invalid parameter audit CSV", "all iterations: pre_solve and iteration rows, requested/effective P,h, conv, selection, power, finite PIN/POUT, balance, smoke"),)

    if config.regression is None:
        return ValidationSummary(metrics, physics, ())

    regression_specs = (
        (
            "max_delta_temperature",
            metrics.max_delta_temperature_k,
            _quantity(
                "temperature",
                config.regression.max_delta_temperature.reference,
            ).value,
            _quantity(
                "temperature",
                config.regression.max_delta_temperature.absolute_tolerance,
            ).value,
            "K",
        ),
        (
            "max_displacement",
            metrics.max_displacement_um,
            _quantity(
                "displacement",
                config.regression.max_displacement.reference,
            ).value,
            _quantity(
                "displacement",
                config.regression.max_displacement.absolute_tolerance,
            ).value,
            "um",
        ),
        (
            "detuning",
            metrics.detuning_khz,
            _quantity("detuning", config.regression.detuning.reference).value,
            _quantity(
                "detuning",
                config.regression.detuning.absolute_tolerance,
            ).value,
            "kHz",
        ),
    )
    regression = tuple(
        GateResult(
            name,
            abs(actual - reference) <= tolerance,
            "ERROR",
            f"{actual:.12g} {unit}",
            f"{reference:.12g} ± {tolerance:.12g} {unit}",
        )
        for name, actual, reference, tolerance, unit in regression_specs
    )
    return ValidationSummary(metrics, physics, regression)
