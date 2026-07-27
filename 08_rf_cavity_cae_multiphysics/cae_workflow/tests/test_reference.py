from __future__ import annotations

import csv
from pathlib import Path

import pytest

from cae_workflow.config import load_config
from cae_workflow.reference import validate_baseline_outputs
from cae_workflow.runner import (
    prepare_comsol_preferences,
    validate_frozen_reference,
)


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(
    not (ROOT / "runs").is_dir() or not (ROOT.parent / "models").is_dir(),
    reason="requires optional local models and frozen result evidence",
)
CONFIG = ROOT / "configs" / "baseline_40w.yaml"
UNKNOWN_CONFIG = ROOT / "configs" / "gui_cases" / "m3_p60_h3000.yaml"


def test_frozen_phase38_reference_passes_both_gate_sets() -> None:
    summary = validate_frozen_reference(load_config(CONFIG))
    assert summary.physics_passed
    assert summary.regression_passed
    assert summary.metrics.iteration == 3
    assert abs(summary.metrics.detuning_khz + 8.4148222222214) < 1e-9


def test_bad_mode_correlation_fails_physics_gate(tmp_path: Path) -> None:
    config = load_config(CONFIG)
    paths = config.resolve_paths()
    rows = list(csv.DictReader(paths.reference_iteration_csv.open(encoding="utf-8")))
    rows[-1]["mode_correlation"] = "0.5"
    bad = tmp_path / "iteration.csv"
    with bad.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    summary = validate_baseline_outputs(
        config,
        bad,
        paths.reference_mapping_csv,
        paths.reference_qsh_csv,
    )
    assert not summary.physics_passed
    assert any(
        gate.name == "mode_correlation" and not gate.passed
        for gate in summary.physics_gates
    )


def test_generated_comsol_preferences_allow_isolated_file_io(
    tmp_path: Path,
) -> None:
    prefs = prepare_comsol_preferences(tmp_path)
    for name in ("comsol.prefs", "comsolserver.prefs"):
        content = (prefs / name).read_text(encoding="utf-8")
        assert "security.external.filepermission=full" in content


def test_unknown_condition_has_no_regression_pass_flag() -> None:
    config = load_config(UNKNOWN_CONFIG)
    run = ROOT / "runs" / "20260727_203420_gui_p60_h3000_0ecc5a6a" / "workspace" / "results"
    summary = validate_baseline_outputs(
        config,
        run / "phase38_p13a2_iteration_status.csv",
        run / "phase38_p13a2_loss_mapping_audit.csv",
        run / "phase38_p13a2_qsh_audit.csv",
        run / "phase38_m3_parameter_audit.csv",
    )
    assert summary.physics_passed
    assert summary.regression_available is False
    assert summary.regression_passed is None
