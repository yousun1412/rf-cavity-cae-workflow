from __future__ import annotations

from pathlib import Path

from cae_workflow.locate import locate_run
from cae_workflow.state import RunStatus, new_run_state


def test_locate_uses_temporary_sanitized_run_fixture(tmp_path: Path) -> None:
    run = tmp_path / "runs" / "fixture"
    state = new_run_state("fixture", "fixture", "hash", {})
    state.status = RunStatus.FAILED_EXECUTION
    state.save(run / "state.json")
    payload = locate_run("fixture", tmp_path / "runs", tmp_path)
    assert payload["state"]["exists"] is True
    assert payload["report_html"]["exists"] is False
