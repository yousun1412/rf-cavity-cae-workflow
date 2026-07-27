from __future__ import annotations

from pathlib import Path
import csv
import json

import pytest
from pydantic import ValidationError

from cae_workflow.config import load_config
from cae_workflow.runner import _render_m3_parameters
from cae_workflow.reference import _effective_hconv_matches
from cae_workflow.reference import validate_baseline_outputs
from cae_workflow.reporting import generate_report
from cae_workflow.state import new_run_state


ROOT = Path(__file__).resolve().parents[1]
M3 = ROOT / "configs" / "m3_baseline_40w_h2000.yaml"
M3_LOW = ROOT / "configs" / "m3_power_low_20w_h2000.yaml"
M3_HIGH = ROOT / "configs" / "m3_power_high_80w_h2000.yaml"
M3_WEAK = ROOT / "configs" / "m3_cooling_weak_40w_h1000.yaml"
M3_STRONG = ROOT / "configs" / "m3_cooling_strong_40w_h4000.yaml"
pytestmark = pytest.mark.skipif(
    not (ROOT.parent / "results").is_dir(),
    reason="requires optional local frozen Phase38 CSV evidence",
)


def test_m3_template_tokens_render_once() -> None:
    config = load_config(M3)
    template = config.resolve_paths().parameterized_template
    assert template is not None
    text = template.read_text(encoding="utf-8")
    assert text.count("**M3_TOTAL_POWER_W**") == 1
    assert text.count("**M3_HCONV_W_M2K**") == 1
    rendered = _render_m3_parameters(config)
    assert "TOTAL_POWER_W=40" in rendered
    assert "HCONV_W_M2K=2000" in rendered


@pytest.mark.parametrize("raw", ["2000[W/(m^2*K)]", "2000.0[W/(m^2*K)]"])
def test_effective_hconv_equivalent_numeric_values_pass(raw: str) -> None:
    assert _effective_hconv_matches(raw, 2000.0)


@pytest.mark.parametrize("raw", ["2001[W/(m^2*K)]", "2000[W/(m*K)]", "2000", "nan[W/(m^2*K)]"])
def test_effective_hconv_wrong_value_or_unit_fails(raw: str) -> None:
    assert not _effective_hconv_matches(raw, 2000.0)


@pytest.mark.parametrize("old,new", [("40[W]", "19[W]"), ("40[W]", "81[W]"), ("2000[W/(m^2*K)]", "999[W/(m^2*K)]"), ("2000[W/(m^2*K)]", "4001[W/(m^2*K)]"), ("40[W]", "40[K]")])
def test_m3_invalid_inputs_fail_before_run_directory(tmp_path: Path, old: str, new: str) -> None:
    text = M3.read_text(encoding="utf-8").replace(old, new, 1)
    path = tmp_path / "bad.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)


FIELDS = ["record_type","iteration","requested_power_W","requested_h_W_m2K","effective_hconv","conv_tag","conv_type","conv_active","selection_count","selection","mapped_power_W","PIN_W","POUT_W","balance","zero_smoke_max_displacement_m","status"]
SEL = "2|6|7|8|9|10|13|14|17|18|21|22|25|26|29|30|35|36|39|40|43|44|49|50|51|52|53|54"


def _audit_rows(power: float = 40.0, hconv: float = 2000.0) -> list[dict[str, str]]:
    rows=[]
    for i in range(1,4):
        base={"iteration":str(i),"requested_power_W":str(power),"requested_h_W_m2K":str(hconv),"effective_hconv":f"{hconv}[W/(m^2*K)]","conv_tag":"conv","conv_type":"HeatFluxBoundary","conv_active":"true","selection_count":"28","selection":SEL,"status":"PASS"}
        rows.append({**base,"record_type":"pre_solve","mapped_power_W":"","PIN_W":"","POUT_W":"","balance":"","zero_smoke_max_displacement_m":""})
        rows.append({**base,"record_type":"iteration","mapped_power_W":str(power),"PIN_W":str(power),"POUT_W":str(power),"balance":"0","zero_smoke_max_displacement_m":"0"})
    return rows


def _write_audit(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer=csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader(); writer.writerows(rows)


def test_complete_m3_audit_csv_passes_formal_validation(tmp_path: Path) -> None:
    config=load_config(M3); audit=tmp_path/"audit.csv"; _write_audit(audit,_audit_rows()); p=config.resolve_paths()
    summary=validate_baseline_outputs(config,p.reference_iteration_csv,p.reference_mapping_csv,p.reference_qsh_csv,audit)
    assert summary.physics_passed and summary.regression_passed


@pytest.mark.parametrize("mutate", [lambda r:r.pop(), lambda r:r.__setitem__(0,{**r[0],"status":"FAIL"}), lambda r:r.__setitem__(1,{**r[1],"effective_hconv":"2000[W/(m*K)]"})])
def test_m3_audit_missing_or_bad_records_fail(tmp_path: Path, mutate: object) -> None:
    rows=_audit_rows(); mutate(rows)  # type: ignore[operator]
    audit=tmp_path/"audit.csv"; _write_audit(audit,rows); config=load_config(M3); p=config.resolve_paths()
    assert not validate_baseline_outputs(config,p.reference_iteration_csv,p.reference_mapping_csv,p.reference_qsh_csv,audit).physics_passed


def _copy_power_reference_files(
    tmp_path: Path,
    power_w: float,
    delta_temperature_k: float,
    displacement_um: float,
    detuning_khz: float,
) -> tuple[Path, Path, Path]:
    config = load_config(M3)
    paths = config.resolve_paths()
    iteration = tmp_path / "iteration.csv"
    mapping = tmp_path / "mapping.csv"
    qsh = tmp_path / "qsh.csv"
    for source, target in ((paths.reference_iteration_csv, iteration), (paths.reference_mapping_csv, mapping), (paths.reference_qsh_csv, qsh)):
        rows = list(csv.DictReader(source.open(encoding="utf-8-sig", newline="")))
        with target.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    iteration_rows = list(csv.DictReader(iteration.open(encoding="utf-8", newline="")))
    final = iteration_rows[-1]
    final["Tmax_K"] = str(293.15 + delta_temperature_k)
    final["max_displacement_m"] = str(displacement_um * 1e-6)
    cold = 1597548463.454693
    final["frequency_Hz"] = str(cold + detuning_khz * 1000.0)
    with iteration.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=iteration_rows[0].keys())
        writer.writeheader()
        writer.writerows(iteration_rows)
    mapping_rows = list(csv.DictReader(mapping.open(encoding="utf-8", newline="")))
    for row in mapping_rows:
        row["power_W"] = str(float(row["power_W"]) * power_w / 40.0)
    with mapping.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=mapping_rows[0].keys())
        writer.writeheader()
        writer.writerows(mapping_rows)
    return iteration, mapping, qsh


def test_20w_config_audit_and_own_regression_reference_pass(tmp_path: Path) -> None:
    config = load_config(M3_LOW)
    assert config.total_power_w == 20.0
    assert config.hconv_w_m2k == 2000.0
    audit = tmp_path / "audit.csv"
    _write_audit(audit, _audit_rows(20.0))
    iteration, mapping, qsh = _copy_power_reference_files(tmp_path, 20.0, 0.14619573180039, 0.223504251534104, -4.205060938835144)
    summary = validate_baseline_outputs(config, iteration, mapping, qsh, audit)
    assert summary.physics_passed and summary.regression_passed
    gate = next(gate for gate in summary.physics_gates if gate.name == "mapped_power")
    assert gate.expected == "20 W ± 1e-8 W"


def test_20w_audit_with_40w_values_fails(tmp_path: Path) -> None:
    config = load_config(M3_LOW)
    audit = tmp_path / "audit.csv"
    _write_audit(audit, _audit_rows(40.0))
    iteration, mapping, qsh = _copy_power_reference_files(tmp_path, 20.0, 0.14619573180039, 0.223504251534104, -4.205060938835144)
    assert not validate_baseline_outputs(config, iteration, mapping, qsh, audit).physics_passed


def test_20w_report_displays_requested_power_and_hconv(tmp_path: Path) -> None:
    config = load_config(M3_LOW)
    state = new_run_state("test_20w", config.name, "hash", {}, config.workflow_mode, {"requested_power_W": 20.0, "requested_h_W_m2K": 2000.0})
    (tmp_path / "state.json").write_text(state.model_dump_json(), encoding="utf-8")
    report = generate_report(tmp_path).read_text(encoding="utf-8")
    assert "test_20w (20.0 W, h=2000.0 W/(m^2*K))" in report
    assert "requested_power_W`:\n  - `20.0" not in report
    assert "`requested_power_W`: `20.0`" in report
    assert "fixed 20.0 W total power, h=2000.0 W/(m^2*K)" in report


def test_80w_config_audit_and_own_regression_reference_pass(tmp_path: Path) -> None:
    config = load_config(M3_HIGH)
    assert config.total_power_w == 80.0
    assert config.hconv_w_m2k == 2000.0
    audit = tmp_path / "audit.csv"
    _write_audit(audit, _audit_rows(80.0))
    iteration, mapping, qsh = _copy_power_reference_files(tmp_path, 80.0, 0.584782927201672, 0.894017006136336, -16.816605221033096)
    summary = validate_baseline_outputs(config, iteration, mapping, qsh, audit)
    assert summary.physics_passed and summary.regression_passed
    gate = next(gate for gate in summary.physics_gates if gate.name == "mapped_power")
    assert gate.expected == "80 W ± 1e-8 W"


@pytest.mark.parametrize("wrong_power", [20.0, 40.0])
def test_80w_audit_with_lower_power_values_fails(tmp_path: Path, wrong_power: float) -> None:
    config = load_config(M3_HIGH)
    audit = tmp_path / "audit.csv"
    _write_audit(audit, _audit_rows(wrong_power))
    iteration, mapping, qsh = _copy_power_reference_files(tmp_path, 80.0, 0.584782927201672, 0.894017006136336, -16.816605221033096)
    assert not validate_baseline_outputs(config, iteration, mapping, qsh, audit).physics_passed


def test_80w_report_displays_requested_power_and_hconv(tmp_path: Path) -> None:
    config = load_config(M3_HIGH)
    state = new_run_state("test_80w", config.name, "hash", {}, config.workflow_mode, {"requested_power_W": 80.0, "requested_h_W_m2K": 2000.0})
    (tmp_path / "state.json").write_text(state.model_dump_json(), encoding="utf-8")
    report = generate_report(tmp_path).read_text(encoding="utf-8")
    assert "test_80w (80.0 W, h=2000.0 W/(m^2*K))" in report
    assert "`requested_power_W`: `80.0`" in report


def test_weak_cooling_config_audit_and_own_regression_reference_pass(tmp_path: Path) -> None:
    config = load_config(M3_WEAK)
    assert config.total_power_w == 40.0
    assert config.hconv_w_m2k == 1000.0
    audit = tmp_path / "audit.csv"
    _write_audit(audit, _audit_rows(40.0, 1000.0))
    iteration, mapping, qsh = _copy_power_reference_files(tmp_path, 40.0, 0.547507709961224, 0.859113084260238, -15.742589051961899)
    summary = validate_baseline_outputs(config, iteration, mapping, qsh, audit)
    assert summary.physics_passed and summary.regression_passed
    assert next(gate for gate in summary.physics_gates if gate.name == "mapped_power").expected == "40 W ± 1e-8 W"


def test_weak_cooling_audit_with_h2000_fails(tmp_path: Path) -> None:
    config = load_config(M3_WEAK)
    audit = tmp_path / "audit.csv"
    _write_audit(audit, _audit_rows(40.0, 2000.0))
    iteration, mapping, qsh = _copy_power_reference_files(tmp_path, 40.0, 0.547507709961224, 0.859113084260238, -15.742589051961899)
    assert not validate_baseline_outputs(config, iteration, mapping, qsh, audit).physics_passed


def test_weak_cooling_report_displays_requested_power_and_hconv(tmp_path: Path) -> None:
    config = load_config(M3_WEAK)
    state = new_run_state("test_h1000", config.name, "hash", {}, config.workflow_mode, {"requested_power_W": 40.0, "requested_h_W_m2K": 1000.0})
    (tmp_path / "state.json").write_text(state.model_dump_json(), encoding="utf-8")
    report = generate_report(tmp_path).read_text(encoding="utf-8")
    assert "test_h1000 (40.0 W, h=1000.0 W/(m^2*K))" in report
    assert "`requested_h_W_m2K`: `1000.0`" in report


def test_strong_cooling_config_audit_and_own_regression_reference_pass(tmp_path: Path) -> None:
    config = load_config(M3_STRONG)
    assert config.total_power_w == 40.0
    assert config.hconv_w_m2k == 4000.0
    audit = tmp_path / "audit.csv"
    _write_audit(audit, _audit_rows(40.0, 4000.0))
    iteration, mapping, qsh = _copy_power_reference_files(tmp_path, 40.0, 0.156618105158657, 0.22747046200467, -4.423817211866379)
    summary = validate_baseline_outputs(config, iteration, mapping, qsh, audit)
    assert summary.physics_passed and summary.regression_passed
    assert next(gate for gate in summary.physics_gates if gate.name == "mapped_power").expected == "40 W ± 1e-8 W"


@pytest.mark.parametrize("wrong_hconv", [1000.0, 2000.0])
def test_strong_cooling_audit_with_lower_hconv_fails(tmp_path: Path, wrong_hconv: float) -> None:
    config = load_config(M3_STRONG)
    audit = tmp_path / "audit.csv"
    _write_audit(audit, _audit_rows(40.0, wrong_hconv))
    iteration, mapping, qsh = _copy_power_reference_files(tmp_path, 40.0, 0.156618105158657, 0.22747046200467, -4.423817211866379)
    assert not validate_baseline_outputs(config, iteration, mapping, qsh, audit).physics_passed


def test_strong_cooling_report_displays_requested_power_and_hconv(tmp_path: Path) -> None:
    config = load_config(M3_STRONG)
    state = new_run_state("test_h4000", config.name, "hash", {}, config.workflow_mode, {"requested_power_W": 40.0, "requested_h_W_m2K": 4000.0})
    (tmp_path / "state.json").write_text(state.model_dump_json(), encoding="utf-8")
    report = generate_report(tmp_path).read_text(encoding="utf-8")
    assert "test_h4000 (40.0 W, h=4000.0 W/(m^2*K))" in report
    assert "`requested_h_W_m2K`: `4000.0`" in report
