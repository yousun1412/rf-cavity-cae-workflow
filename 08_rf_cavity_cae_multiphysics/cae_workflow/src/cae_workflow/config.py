from __future__ import annotations

import re
import math
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator


_QUANTITY = re.compile(
    r"^\s*(?P<value>[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"\s*\[(?P<unit>[^\]]+)\]\s*$"
)


class Quantity(BaseModel):
    model_config = ConfigDict(frozen=True)
    value: float
    unit: str

    @classmethod
    def parse(cls, raw: str, allowed_units: set[str]) -> "Quantity":
        if not isinstance(raw, str):
            raise ValueError("有量纲参数必须写成带单位字符串，例如 '40[W]'")
        match = _QUANTITY.match(raw)
        if not match:
            raise ValueError(f"无效的有量纲参数: {raw!r}")
        unit = match.group("unit").replace(" ", "")
        normalized = {item.replace(" ", ""): item for item in allowed_units}
        if unit not in normalized:
            raise ValueError(
                f"单位 {match.group('unit')!r} 不受支持；允许: {sorted(allowed_units)}"
            )
        return cls(value=float(match.group("value")), unit=normalized[unit])


class SourceConfig(BaseModel):
    java: Path
    cold_rf_model: Path
    thermal_structural_model: Path
    reference_iteration_csv: Path
    reference_mapping_csv: Path
    reference_qsh_csv: Path
    parameterized_template: Path | None = None


class ParameterConfig(BaseModel):
    total_power: str
    convection_coefficient: str
    contour_points: int = Field(ge=3)
    max_outer_iterations: int = Field(ge=1, le=50)

    @property
    def total_power_quantity(self) -> Quantity:
        return Quantity.parse(self.total_power, {"W", "kW"})

    @property
    def convection_quantity(self) -> Quantity:
        return Quantity.parse(
            self.convection_coefficient,
            {"W/(m^2*K)", "W/(m²*K)"},
        )


class ExecutionConfig(BaseModel):
    comsol_bin: Path
    timeout_minutes: int = Field(default=120, ge=1)


class ValidationConfig(BaseModel):
    mode_correlation_min: float = Field(ge=0, le=1)
    thermal_balance_error_max: float = Field(gt=0)
    loss_fraction_l1_change_max: float = Field(gt=0)
    relative_temperature_change_max: float = Field(gt=0)
    relative_displacement_change_max: float = Field(gt=0)
    frequency_change_hz_max: float = Field(gt=0)
    required_consecutive_passes: int = Field(ge=1)


class RegressionMetric(BaseModel):
    reference: str
    absolute_tolerance: str


class RegressionConfig(BaseModel):
    max_delta_temperature: RegressionMetric
    max_displacement: RegressionMetric
    detuning: RegressionMetric


class WorkflowConfig(BaseModel):
    schema_version: str
    workflow_mode: str = "m1_legacy"
    name: str = Field(pattern=r"^[A-Za-z0-9_-]+$")
    project_root: Path
    run_root: Path
    source: SourceConfig
    parameters: ParameterConfig
    execution: ExecutionConfig
    validation: ValidationConfig
    regression: RegressionConfig | None = None
    config_path: Path = Field(exclude=True)

    @model_validator(mode="after")
    def enforce_m1_baseline(self) -> "WorkflowConfig":
        if self.workflow_mode not in {"m1_legacy", "m3_parameterized"}:
            raise ValueError("workflow_mode must be m1_legacy or m3_parameterized")
        power = self.parameters.total_power_quantity
        if power.unit == "kW":
            power_w = power.value * 1000
        else:
            power_w = power.value
        if not math.isfinite(power_w) or power_w <= 0:
            raise ValueError("total_power must be finite and positive")
        h = self.parameters.convection_quantity
        if not math.isfinite(h.value) or h.value <= 0:
            raise ValueError("convection_coefficient must be finite and positive")
        if self.workflow_mode == "m1_legacy" and abs(power_w - 40.0) > 1e-12:
            raise ValueError("M1 legacy P13A2 runner只支持固定40 W基准")
        if self.workflow_mode == "m1_legacy" and abs(h.value - 2000.0) > 1e-12:
            raise ValueError("M1输入模型只支持h=2000 W/(m^2*K)基准")
        if self.parameters.contour_points != 27:
            raise ValueError("M1 legacy P13A2 runner只支持27点轮廓")
        if self.parameters.max_outer_iterations != 5:
            raise ValueError("M1 legacy P13A2 runner固定最多5轮")
        if self.workflow_mode == "m3_parameterized":
            if not 20.0 <= power_w <= 80.0:
                raise ValueError("M3 total_power must be within 20-80 W")
            if not 1000.0 <= h.value <= 4000.0:
                raise ValueError("M3 convection_coefficient must be within 1000-4000 W/(m^2*K)")
            if self.source.parameterized_template is None:
                raise ValueError("M3 configuration requires source.parameterized_template")
        return self

    @property
    def total_power_w(self) -> float:
        quantity = self.parameters.total_power_quantity
        return quantity.value * 1000.0 if quantity.unit == "kW" else quantity.value

    @property
    def hconv_w_m2k(self) -> float:
        return self.parameters.convection_quantity.value

    def resolve_paths(self) -> "ResolvedPaths":
        config_dir = self.config_path.parent
        project_root = (config_dir / self.project_root).resolve()
        run_root = (config_dir / self.run_root).resolve()
        return ResolvedPaths(
            project_root=project_root,
            run_root=run_root,
            java=(project_root / self.source.java).resolve(),
            cold_rf_model=(project_root / self.source.cold_rf_model).resolve(),
            thermal_structural_model=(
                project_root / self.source.thermal_structural_model
            ).resolve(),
            reference_iteration_csv=(
                project_root / self.source.reference_iteration_csv
            ).resolve(),
            reference_mapping_csv=(
                project_root / self.source.reference_mapping_csv
            ).resolve(),
            reference_qsh_csv=(
                project_root / self.source.reference_qsh_csv
            ).resolve(),
            comsol_bin=self.execution.comsol_bin.resolve(),
            parameterized_template=(project_root / self.source.parameterized_template).resolve()
            if self.source.parameterized_template else None,
        )


class ResolvedPaths(BaseModel):
    model_config = ConfigDict(frozen=True)
    project_root: Path
    run_root: Path
    java: Path
    cold_rf_model: Path
    thermal_structural_model: Path
    reference_iteration_csv: Path
    reference_mapping_csv: Path
    reference_qsh_csv: Path
    comsol_bin: Path
    parameterized_template: Path | None = None


def load_config(path: Path) -> WorkflowConfig:
    config_path = path.resolve()
    with config_path.open("r", encoding="utf-8") as handle:
        raw: dict[str, Any] = yaml.safe_load(handle)
    return WorkflowConfig.model_validate({**raw, "config_path": config_path})


def check_required_paths(config: WorkflowConfig, require_comsol: bool) -> list[str]:
    paths = config.resolve_paths()
    required = {
        "project_root": paths.project_root,
        "java": paths.java,
        "cold_rf_model": paths.cold_rf_model,
        "thermal_structural_model": paths.thermal_structural_model,
        "reference_iteration_csv": paths.reference_iteration_csv,
        "reference_mapping_csv": paths.reference_mapping_csv,
        "reference_qsh_csv": paths.reference_qsh_csv,
    }
    if config.workflow_mode == "m3_parameterized":
        required["parameterized_template"] = paths.parameterized_template
    if require_comsol:
        required.update(
            {
                "comsolcompile": paths.comsol_bin / "comsolcompile.exe",
                "comsolbatch": paths.comsol_bin / "comsolbatch.exe",
            }
        )
    return [f"{name}: {path}" for name, path in required.items() if not path.exists()]
