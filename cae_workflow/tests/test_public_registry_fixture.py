from __future__ import annotations

import json
from pathlib import Path

from cae_workflow.registry import build_registry, list_registry_runs, registry_stats
from cae_workflow.state import RunStatus, new_run_state


def _write_run(root: Path, run_id: str, status: RunStatus, *, physics: bool, regression: bool | None) -> None:
    run = root / "runs" / run_id
    state = new_run_state(run_id, "fixture", "config-hash", {"java": "a", "cold_rf_model": "b", "thermal_structural_model": "c"})
    state.status = status
    state.metrics = {"max_delta_temperature_K": 0.25, "max_displacement_um": 0.4, "detuning_kHz": -8.0}
    state.save(run / "state.json")
    (run / "validation.json").write_text(
        json.dumps({"physics_passed": physics, "regression_available": regression is not None, "regression_passed": regression, "physics_gates": [], "regression_gates": []}),
        encoding="utf-8",
    )
    (run / "report").mkdir(parents=True, exist_ok=True)
    (run / "report" / "report.md").write_text("fixture", encoding="utf-8")


def test_registry_builds_from_sanitized_temporary_run_fixture(tmp_path: Path) -> None:
    root = tmp_path / "workflow"
    _write_run(root, "accepted", RunStatus.ACCEPTED, physics=True, regression=True)
    _write_run(root, "no-reference", RunStatus.PHYSICS_VALID_NO_REFERENCE, physics=True, regression=None)
    build_registry(Path("registry/fixture.sqlite"), workflow_root=root)
    database = root / "registry" / "fixture.sqlite"
    stats = registry_stats(database)
    assert stats["metadata"]["indexed_run_count"] == 2
    assert stats["status_counts"] == {"ACCEPTED": 1, "PHYSICS_VALID_NO_REFERENCE": 1}
    assert [item["run_id"] for item in list_registry_runs(database, status="ACCEPTED")] == ["accepted"]
