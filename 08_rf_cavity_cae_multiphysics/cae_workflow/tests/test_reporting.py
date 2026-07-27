from __future__ import annotations

from pathlib import Path

from cae_workflow.reporting import generate_reports, solver_root_cause_evidence
from cae_workflow.state import RunStatus, new_run_state


def test_failed_run_reports_include_diagnosis_and_escape_html(tmp_path: Path) -> None:
    state = new_run_state("bad<run>", "baseline", "hash&value", {"java": "source<hash>"})
    state.status = RunStatus.FAILED_EXECUTION
    state.stages = {"preflight": "SUCCEEDED", "legacy_p13a2": "FAILED"}
    state.error = "RuntimeError: <file access denied & retry path>"
    state.save(tmp_path / "state.json")
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "comsolbatch.log").write_text(
        "P13A2_FAILURE,old <cause>\n"
        "P13A2_ITERATION,iteration=3,gate=true,streak=2\n"
        "P13A2_FAILURE,java.security.AccessControlException: <write & denied>",
        encoding="utf-8",
    )
    reports = generate_reports(tmp_path)
    markdown = reports.markdown.read_text(encoding="utf-8")
    html = reports.html.read_text(encoding="utf-8")
    assert "## Failure diagnosis" in markdown
    assert "Recorded failed stage: `legacy_p13a2`" in markdown
    assert "P13A2_FAILURE,java.security.AccessControlException: <write & denied>" in markdown
    assert "Wrapper/downstream error" in markdown
    assert "cannot be extracted or claimed as verified metrics" in markdown
    assert "iteration-3 convergence event" in markdown
    assert "bad&lt;run&gt;" in html
    assert "hash&amp;value" in html
    assert "&lt;file access denied &amp; retry path&gt;" in html
    assert "&lt;write &amp; denied&gt;" in html


def test_solver_evidence_uses_last_failure_and_missing_log_is_safe(tmp_path: Path) -> None:
    assert solver_root_cause_evidence(tmp_path) is None
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "comsolbatch.log").write_text(
        "P13A2_FAILURE,first\nP13A2_FAILURE,last", encoding="utf-8"
    )
    assert solver_root_cause_evidence(tmp_path) == "P13A2_FAILURE,last"


def test_accepted_html_contains_required_sections(tmp_path: Path) -> None:
    state = new_run_state("accepted", "baseline", "hash", {"java": "source"})
    state.status = RunStatus.ACCEPTED
    state.stages = {"validation": "SUCCEEDED"}
    state.metrics = {"detuning_khz": -8.4}
    state.save(tmp_path / "state.json")
    html = generate_reports(tmp_path).html.read_text(encoding="utf-8")
    for section in ("Status", "Input identity", "Stage status", "Key metrics", "Claim boundary"):
        assert f"<h2>{section}</h2>" in html
    assert "Solver/root-cause evidence" not in html
