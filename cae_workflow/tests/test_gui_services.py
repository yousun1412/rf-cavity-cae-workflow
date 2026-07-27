from __future__ import annotations

from pathlib import Path

import pytest
import tomllib

from gui import services
from cae_workflow.environment import ComsolEnvironment
from cae_workflow.state import RunStatus, new_run_state


ROOT = Path(__file__).resolve().parents[1]
ACCEPTED = "20260727_165103_m3_cooling_strong_40w_h4000_59605996"
FAILED = "20260727_151541_m3_baseline_40w_h2000_9fd09051"


def _fake_root(tmp_path: Path) -> Path:
    root = tmp_path / "workflow"
    run_dir = root / "runs" / "accepted"
    state = new_run_state("accepted", "accepted", "hash", {})
    state.status = RunStatus.ACCEPTED
    state.metrics = {"max_delta_temperature_k": 1.0}
    state.save(run_dir / "state.json")
    (run_dir / "report").mkdir()
    (run_dir / "report" / "report.html").write_text("<script>unsafe()</script><h1>report</h1>", encoding="utf-8")
    failed = new_run_state("failed", "failed", "hash2", {})
    failed.status = RunStatus.FAILED_EXECUTION
    failed.save(root / "runs" / "failed" / "state.json")
    (root / "configs" / "runs" / "diagnostic").mkdir(parents=True)
    diagnostic = new_run_state("diagnostic", "diagnostic", "hash3", {})
    diagnostic.save(root / "configs" / "runs" / "diagnostic" / "state.json")
    return root


def test_services_list_formal_runs_without_sqlite_and_keep_failures(tmp_path: Path) -> None:
    root = _fake_root(tmp_path)
    runs = services.formal_runs(root)
    assert not (root / "registry").exists()
    assert {run.run_id for run in runs} == {"accepted", "failed"}
    assert next(run for run in runs if run.run_id == "failed").status == "FAILED_EXECUTION"
    assert services.overview(root) == {"formal_run_count": 2, "accepted_count": 1, "failed_count": 1}


def test_existing_accepted_and_failure_statuses_are_not_reclassified() -> None:
    if not (ROOT / "runs").is_dir():
        pytest.skip("requires optional local formal-run evidence")
    statuses = {run.run_id: run.status for run in services.formal_runs(ROOT)}
    assert statuses[ACCEPTED] == "ACCEPTED"
    assert statuses[FAILED] == "FAILED_PHYSICS_GATE"


def test_gui_source_has_explicit_no_reference_label_and_no_false_regression_pass() -> None:
    app = (ROOT / "gui" / "app.py").read_text(encoding="utf-8")
    assert 'columns[1].metric("内部基准通过"' in app
    assert "计算完成｜物理检查通过｜无内部基准" in app
    assert 'if not validation.get("regression_available")' in app
    assert 'st.query_params.get("page")' in app


def test_missing_metrics_remain_unavailable_not_zero(tmp_path: Path) -> None:
    root = _fake_root(tmp_path)
    failed = next(run for run in services.formal_runs(root) if run.run_id == "failed")
    assert failed.max_delta_temperature_k is None
    assert services.display_value(failed.max_delta_temperature_k) == "不可用"


def test_locate_returns_readonly_paths_and_report_is_text_only(tmp_path: Path) -> None:
    root = _fake_root(tmp_path)
    payload = services.locate_evidence("accepted", root)
    assert payload["state"]["exists"]
    path, html = services.report_html_text("accepted", root)
    assert path.name == "report.html"
    assert html == "<script>unsafe()</script><h1>report</h1>"
    assert "components" not in (ROOT / "gui" / "app.py").read_text(encoding="utf-8")


def test_page_load_services_do_not_call_comsol_and_doctor_only_returns_discovery(tmp_path: Path, monkeypatch) -> None:
    root = _fake_root(tmp_path)
    monkeypatch.setattr(services, "discover_comsol", lambda **_kwargs: (_ for _ in ()).throw(AssertionError("doctor must not run during page-load services")))
    assert services.overview(root)["formal_run_count"] == 2
    environment = ComsolEnvironment(True, "test", "Windows", "bin", "batch", "compile", ("batch", "-version"), "6.4", (), False)
    monkeypatch.setattr(services, "discover_comsol", lambda **kwargs: environment)
    assert services.check_comsol_environment(root) is environment


def test_services_do_not_write_run_evidence_or_include_diagnostics(tmp_path: Path) -> None:
    root = _fake_root(tmp_path)
    state = root / "runs" / "accepted" / "state.json"
    before = (state.read_bytes(), state.stat().st_mtime_ns)
    services.formal_runs(root)
    services.run_detail("accepted", root)
    services.locate_evidence("accepted", root)
    services.report_html_text("accepted", root)
    after = (state.read_bytes(), state.stat().st_mtime_ns)
    assert after == before
    assert "diagnostic" not in {run.run_id for run in services.formal_runs(root)}


def test_gui_has_no_destructive_or_execution_entrypoints() -> None:
    combined = "\n".join((ROOT / "gui" / name).read_text(encoding="utf-8") for name in ("app.py", "services.py"))
    for forbidden in ("execute_baseline", "subprocess", ".unlink(", "shutil.move", "os.replace", "write_text("):
        assert forbidden not in combined


def test_streamlit_is_fixed_to_localhost_without_usage_statistics() -> None:
    config = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert config["server"]["address"] == "127.0.0.1"
    assert config["browser"]["gatherUsageStats"] is False


def test_start_gui_is_portable_and_explicitly_local_only() -> None:
    script = (ROOT / "Start-GUI.ps1").read_text(encoding="utf-8")
    assert "anaconda\\python.exe" not in script
    assert '[string]$Python = "python"' in script
    assert "--server.address 127.0.0.1" in script
