from __future__ import annotations

import hashlib
import shutil
import sqlite3
from pathlib import Path

import pytest

from cae_workflow import cli
from cae_workflow.campaign import build_campaign_plan
from cae_workflow.registry import RegistryError, build_registry, list_registry_runs, registry_stats


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(
    not (ROOT / "runs").is_dir(),
    reason="requires optional local formal-run evidence; public tests use temporary fixtures",
)


def _evidence_root(tmp_path: Path) -> Path:
    root = tmp_path / "workflow"
    source_runs = ROOT / "runs"
    for source in source_runs.iterdir():
        if not source.is_dir() or not (source / "state.json").is_file():
            continue
        target = root / "runs" / source.name
        target.mkdir(parents=True)
        shutil.copy2(source / "state.json", target / "state.json")
        if (source / "validation.json").is_file():
            shutil.copy2(source / "validation.json", target / "validation.json")
        if (source / "resolved_config.json").is_file():
            shutil.copy2(source / "resolved_config.json", target / "resolved_config.json")
        for directory in ("workspace", "workspace/results", "workspace/tools", "logs"):
            (target / directory).mkdir(parents=True, exist_ok=True)
        for generated in (source / "workspace" / "tools").glob("*.java"):
            shutil.copy2(generated, target / "workspace" / "tools" / generated.name)
        audit = source / "workspace" / "results" / "phase38_m3_parameter_audit.csv"
        if audit.is_file():
            shutil.copy2(audit, target / "workspace" / "results" / audit.name)
        for name in ("report.md", "report.html"):
            report = source / "report" / name
            if report.is_file():
                (target / "report").mkdir(exist_ok=True)
                shutil.copy2(report, target / "report" / name)
    return root


def _build(tmp_path: Path) -> tuple[Path, Path]:
    root = _evidence_root(tmp_path)
    output = Path("registry/cae_runs.sqlite")
    build_registry(output, workflow_root=root)
    return root, root / output


def test_current_formal_evidence_indexes_ten_runs_with_expected_statuses(tmp_path: Path) -> None:
    _root, database = _build(tmp_path)
    stats = registry_stats(database)
    assert stats["metadata"]["indexed_run_count"] == 10
    assert stats["status_counts"] == {"ACCEPTED": 6, "FAILED_PHYSICS_GATE": 2, "PHYSICS_VALID_NO_REFERENCE": 2}


def test_key_accepted_metrics_and_failed_m3_statuses_are_preserved(tmp_path: Path) -> None:
    _root, database = _build(tmp_path)
    rows = {row["run_id"]: row for row in list_registry_runs(database)}
    assert rows["20260727_110043_baseline_40w_e8f4156a"]["max_delta_temperature_K"] == pytest.approx(0.2923914174533593)
    assert rows["20260727_161508_m3_power_low_20w_h2000_da613d88"]["requested_power_W"] == 20.0
    assert rows["20260727_165103_m3_cooling_strong_40w_h4000_59605996"]["requested_h_W_m2K"] == 4000.0
    assert rows["20260727_203420_gui_p60_h3000_0ecc5a6a"]["requested_power_W"] == 60.0
    assert rows["20260727_203420_gui_p60_h3000_0ecc5a6a"]["requested_h_W_m2K"] == 3000.0
    assert rows["20260727_203420_gui_p60_h3000_0ecc5a6a"]["status"] == "PHYSICS_VALID_NO_REFERENCE"
    assert rows["20260727_151541_m3_baseline_40w_h2000_9fd09051"]["status"] == "FAILED_PHYSICS_GATE"
    assert rows["20260727_152827_m3_baseline_40w_h2000_9fd09051"]["status"] == "FAILED_PHYSICS_GATE"


def test_diagnostic_configs_runs_are_not_indexed(tmp_path: Path) -> None:
    root, database = _build(tmp_path)
    assert not (root / "configs" / "runs").exists()
    assert all("105415" not in row["run_id"] for row in list_registry_runs(database))


def test_gates_keep_foreign_key_and_source_order(tmp_path: Path) -> None:
    _root, database = _build(tmp_path)
    connection = sqlite3.connect(database)
    try:
        gates = connection.execute("SELECT gate_order,name FROM gates WHERE run_id=? AND gate_group='physics' ORDER BY gate_order", ("20260727_155647_m3_baseline_40w_h2000_9fd09051",)).fetchall()
        assert gates[0] == (0, "finite_metrics")
        assert gates[-1] == (9, "m3_parameter_audit")
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        connection.close()


def test_missing_validation_failed_execution_is_indexed_with_nullable_gates(tmp_path: Path) -> None:
    root = _evidence_root(tmp_path)
    target = root / "runs" / "20260727_151541_m3_baseline_40w_h2000_9fd09051"
    target.joinpath("state.json").write_text(target.joinpath("state.json").read_text(encoding="utf-8").replace("FAILED_PHYSICS_GATE", "FAILED_EXECUTION"), encoding="utf-8")
    target.joinpath("validation.json").unlink()
    build_registry(Path("registry/cae_runs.sqlite"), workflow_root=root)
    connection = sqlite3.connect(root / "registry" / "cae_runs.sqlite")
    try:
        row = connection.execute("SELECT physics_passed,regression_passed FROM runs WHERE run_id=?", (target.name,)).fetchone()
        assert row == (None, None)
        assert connection.execute("SELECT COUNT(*) FROM gates WHERE run_id=?", (target.name,)).fetchone()[0] == 0
    finally:
        connection.close()


def test_damaged_state_causes_build_failure_with_run_id(tmp_path: Path) -> None:
    root = _evidence_root(tmp_path)
    target = root / "runs" / "20260727_110043_baseline_40w_e8f4156a" / "state.json"
    target.write_text("{broken", encoding="utf-8")
    with pytest.raises(RegistryError, match="20260727_110043_baseline_40w_e8f4156a"):
        build_registry(Path("registry/cae_runs.sqlite"), workflow_root=root)


def test_existing_output_is_rejected_and_failed_replace_preserves_old_database(tmp_path: Path) -> None:
    root, database = _build(tmp_path)
    before = hashlib.sha256(database.read_bytes()).hexdigest()
    with pytest.raises(RegistryError, match="already exists"):
        build_registry(Path("registry/cae_runs.sqlite"), workflow_root=root)
    broken = root / "runs" / "20260727_110043_baseline_40w_e8f4156a" / "state.json"
    broken.write_text("{broken", encoding="utf-8")
    with pytest.raises(RegistryError):
        build_registry(Path("registry/cae_runs.sqlite"), replace=True, workflow_root=root)
    assert hashlib.sha256(database.read_bytes()).hexdigest() == before


def test_integrity_filters_stable_order_and_readonly_list(tmp_path: Path) -> None:
    _root, database = _build(tmp_path)
    before = hashlib.sha256(database.read_bytes()).hexdigest()
    stats = registry_stats(database)
    assert stats["integrity_check"] == "ok"
    assert stats["foreign_key_check"] == []
    accepted = list_registry_runs(database, status="ACCEPTED")
    m3 = list_registry_runs(database, workflow_mode="m3_parameterized")
    assert len(accepted) == 6
    assert len(m3) == 9
    connection = sqlite3.connect(database)
    try:
        expected = [row[0] for row in connection.execute("SELECT run_id FROM runs WHERE status='ACCEPTED' ORDER BY created_at DESC, run_id DESC")]
    finally:
        connection.close()
    assert [row["run_id"] for row in accepted] == expected
    assert hashlib.sha256(database.read_bytes()).hexdigest() == before


def test_portable_relative_paths_are_existing_posix_evidence_paths(tmp_path: Path) -> None:
    root, database = _build(tmp_path)
    connection = sqlite3.connect(database)
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute("SELECT * FROM runs ORDER BY run_id").fetchall()
    finally:
        connection.close()
    fields = ["state_relative_path", "validation_relative_path", "resolved_config_relative_path", "workspace_relative_path", "generated_source_relative_path", "results_relative_path", "parameter_audit_relative_path", "logs_relative_path", "report_md_relative_path", "report_html_relative_path", "run_relative_path"]
    assert len(rows) == 10
    for row in rows:
        assert row["state_relative_path"] == f"runs/{row['run_id']}/state.json"
        assert (root / row["state_relative_path"]).is_file()
        for field in fields:
            value = row[field]
            if value is None:
                continue
            assert "\\" not in value and ".." not in value and ":" not in value
            assert not Path(value).is_absolute()
            assert (root / value).exists()
    accepted = [row for row in rows if row["status"] == "ACCEPTED"]
    assert len(accepted) == 6
    for row in accepted:
        for field in ("resolved_config_relative_path", "workspace_relative_path", "results_relative_path", "logs_relative_path", "report_md_relative_path", "report_html_relative_path"):
            assert row[field] is not None
    m1 = next(row for row in rows if row["run_id"] == "20260727_110043_baseline_40w_e8f4156a")
    m3 = next(row for row in rows if row["run_id"] == "20260727_155647_m3_baseline_40w_h2000_9fd09051")
    assert m1["generated_source_relative_path"].endswith("ComsolPhase38P13A2Fixed40WOuterLoop.java")
    assert m1["parameter_audit_relative_path"] is None
    assert m3["generated_source_relative_path"].endswith("ComsolPhase38M3ParameterizedOuterLoop.java")
    assert m3["parameter_audit_relative_path"].endswith("phase38_m3_parameter_audit.csv")


def test_metadata_source_root_is_portable_runs_literal(tmp_path: Path) -> None:
    _root, database = _build(tmp_path)
    assert registry_stats(database)["metadata"]["schema_version"] == "1.1"
    assert registry_stats(database)["metadata"]["source_root"] == "runs"


def test_status_report_and_campaign_do_not_depend_on_deleted_test_registry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, database = _build(tmp_path)
    database.unlink()
    monkeypatch.setattr(cli, "_workflow_root", lambda: root)
    run_id = "20260727_110043_baseline_40w_e8f4156a"
    assert cli.main(["status", run_id]) == 0
    assert cli.main(["report", run_id]) == 0
    assert build_campaign_plan(ROOT / "campaigns" / "phase38_verified_cases.yaml")["case_count"] == 5
