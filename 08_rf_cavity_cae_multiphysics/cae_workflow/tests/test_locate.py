from __future__ import annotations

from pathlib import Path

import pytest

from cae_workflow.locate import LocateError, locate_run
from cae_workflow.state import new_run_state


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(
    not (ROOT / "runs").is_dir(),
    reason="requires optional local formal and diagnostic evidence",
)
ACCEPTED = "20260727_165103_m3_cooling_strong_40w_h4000_59605996"
FAILED = "20260727_151541_m3_baseline_40w_h2000_9fd09051"


def test_accepted_run_locates_all_primary_evidence_without_sqlite() -> None:
    payload = locate_run(ACCEPTED, ROOT / "runs", ROOT)
    assert payload["run_directory"]["exists"]
    assert payload["state"]["relative_path"] == f"runs/{ACCEPTED}/state.json"
    assert payload["generated_java"]["relative_path"].endswith("ComsolPhase38M3ParameterizedOuterLoop.java")
    assert payload["parameter_audit"]["exists"]
    assert all(item["exists"] for item in payload["result_files"])


def test_failed_run_missing_artifacts_are_reported_not_reclassified(tmp_path: Path) -> None:
    run_dir = tmp_path / "runs" / "failed"
    state = new_run_state("failed", "failed", "hash", {})
    state.save(run_dir / "state.json")
    payload = locate_run("failed", tmp_path / "runs", tmp_path)
    assert payload["state"]["exists"]
    assert not payload["validation"]["exists"]
    assert not payload["workspace"]["exists"]
    assert all(not item["exists"] for item in payload["result_files"])


def test_complete_directory_input_and_diagnostic_root_are_isolated() -> None:
    direct = locate_run((ROOT / "runs" / ACCEPTED).resolve(), ROOT / "runs", ROOT)
    assert direct["run_id"] == ACCEPTED
    diagnostic_root = ROOT / "configs" / "runs"
    diagnostic = locate_run("20260727_105415_baseline_40w_e8f4156a", diagnostic_root, ROOT, diagnostic=True)
    assert diagnostic["diagnostic"] is True
    assert diagnostic["run_directory"]["relative_path"].startswith("configs/runs/")


def test_json_contract_has_classified_artifacts_and_portable_paths() -> None:
    payload = locate_run(ACCEPTED, ROOT / "runs", ROOT)
    assert {"run_directory", "state", "validation", "resolved_config", "workspace", "generated_java", "result_files", "parameter_audit", "console_log", "report_markdown", "report_html"} <= set(payload)
    for name, item in payload.items():
        if name in {"run_id", "diagnostic", "result_files"}:
            continue
        assert set(item) == {"relative_path", "absolute_path", "exists"}
        assert "\\" not in item["relative_path"] and ".." not in item["relative_path"]


@pytest.mark.parametrize("reference", ["../outside", "runs/" + ACCEPTED, Path("C:/outside")])
def test_path_escapes_are_rejected(reference: str | Path) -> None:
    with pytest.raises(LocateError):
        locate_run(reference, ROOT / "runs", ROOT)


def test_locate_does_not_modify_real_run_files() -> None:
    state = ROOT / "runs" / ACCEPTED / "state.json"
    report = ROOT / "runs" / ACCEPTED / "report" / "report.md"
    before = [(path.read_bytes(), path.stat().st_mtime_ns) for path in (state, report)]
    locate_run(ACCEPTED, ROOT / "runs", ROOT)
    after = [(path.read_bytes(), path.stat().st_mtime_ns) for path in (state, report)]
    assert after == before
