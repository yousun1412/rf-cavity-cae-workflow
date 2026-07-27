from __future__ import annotations

from pathlib import Path

import pytest

from cae_workflow.config import load_config
from cae_workflow.hashing import sha256_json
from cae_workflow import runner
from cae_workflow.reporting import generate_reports
from cae_workflow.runner import (
    DuplicateRunError,
    _config_identity,
    create_run,
    execute_baseline,
    source_hashes,
)
from cae_workflow.reference import GateResult, ValidationSummary
from cae_workflow.state import RunStatus, new_run_state


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs" / "baseline_40w.yaml"
pytestmark = pytest.mark.skipif(
    not (ROOT.parent / "models").is_dir(),
    reason="requires optional local model assets",
)


def test_create_run_rejects_identical_accepted_run_unless_forced(tmp_path: Path) -> None:
    config = load_config(CONFIG).model_copy(update={"run_root": tmp_path})
    run_id = "prior"
    state = new_run_state(run_id, config.name, sha256_json(_config_identity(config)), source_hashes(config))
    state.status = RunStatus.ACCEPTED
    state.save(tmp_path / run_id / "state.json")
    with pytest.raises(DuplicateRunError, match="identical completed"):
        create_run(config)
    created_dir, created_state = create_run(config, force=True)
    assert created_dir.exists()
    assert created_state.status is RunStatus.CREATED


def test_status_from_validation_distinguishes_reference_availability() -> None:
    metrics = runner.validate_frozen_reference(load_config(CONFIG)).metrics
    passing = (GateResult("physics", True, "ERROR", "ok", "ok"),)
    failing = (GateResult("physics", False, "ERROR", "bad", "ok"),)
    regression_pass = (GateResult("regression", True, "ERROR", "ok", "ok"),)
    regression_fail = (GateResult("regression", False, "ERROR", "bad", "ok"),)
    assert runner.status_from_validation(ValidationSummary(metrics, failing, regression_pass)) is RunStatus.FAILED_PHYSICS_GATE
    assert runner.status_from_validation(ValidationSummary(metrics, passing, ())) is RunStatus.PHYSICS_VALID_NO_REFERENCE
    assert runner.status_from_validation(ValidationSummary(metrics, passing, regression_fail)) is RunStatus.PHYSICS_VALID_BUT_REGRESSION_DRIFT
    assert runner.status_from_validation(ValidationSummary(metrics, passing, regression_pass)) is RunStatus.ACCEPTED


def test_execute_failure_returns_terminal_state_for_report_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = load_config(CONFIG).model_copy(update={"run_root": tmp_path})

    def fail_preflight(*_args: object, **_kwargs: object) -> Path:
        raise OSError("isolated workspace permission denied")

    monkeypatch.setattr(runner, "prepare_legacy_workspace", fail_preflight)
    run_dir, state = execute_baseline(config)
    assert state.status is RunStatus.FAILED_EXECUTION
    assert state.stages["preflight"] == "FAILED"
    reports = generate_reports(run_dir)
    assert reports.markdown.exists()
    assert "isolated workspace permission denied" in reports.markdown.read_text(encoding="utf-8")
