from __future__ import annotations

from pathlib import Path
import json

import pytest

from cae_workflow.run_query import (
    RunLookupError,
    find_accepted_duplicate,
    list_runs,
    resolve_run_reference,
)
from cae_workflow.state import RunStatus, new_run_state
from cae_workflow.identity import portable_config_identity


def _write_state(root: Path, run_id: str, status: RunStatus) -> Path:
    run_dir = root / run_id
    run_dir.mkdir(parents=True)
    state = new_run_state(run_id, "baseline", "config", {"java": "hash"})
    state.status = status
    state.metrics = {"detuning_khz": -8.4}
    state.save(run_dir / "state.json")
    return run_dir


def test_resolve_run_id_and_complete_directory(tmp_path: Path) -> None:
    run_dir = _write_state(tmp_path, "run-1", RunStatus.ACCEPTED)
    assert resolve_run_reference("run-1", tmp_path) == run_dir.resolve()
    assert resolve_run_reference(run_dir, tmp_path) == run_dir.resolve()


def test_missing_run_reference_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(RunLookupError, match="state was not found"):
        resolve_run_reference("missing", tmp_path)


def test_formal_list_is_limited_to_given_root(tmp_path: Path) -> None:
    formal = tmp_path / "runs"
    diagnostic = tmp_path / "configs" / "runs"
    _write_state(formal, "accepted", RunStatus.ACCEPTED)
    _write_state(diagnostic, "failed", RunStatus.FAILED_EXECUTION)
    assert [record.state.run_id for record in list_runs(formal)] == ["accepted"]


@pytest.mark.parametrize("status", [RunStatus.ACCEPTED, RunStatus.PHYSICS_VALID_NO_REFERENCE])
def test_duplicate_requires_completed_status_and_all_hashes(tmp_path: Path, status: RunStatus) -> None:
    run_dir = _write_state(tmp_path, "accepted", RunStatus.ACCEPTED)
    state_path = run_dir / "state.json"
    state = new_run_state("accepted", "baseline", "same", {"java": "one", "model": "two"})
    state.status = status
    state.save(state_path)
    found = find_accepted_duplicate(tmp_path, "same", {"java": "one", "model": "two"})
    assert found is not None
    assert found.run_dir == run_dir.resolve()
    assert find_accepted_duplicate(tmp_path, "same", {"java": "different", "model": "two"}) is None


def test_duplicate_ignores_physics_gate_failure(tmp_path: Path) -> None:
    run_dir = _write_state(tmp_path, "failed", RunStatus.FAILED_PHYSICS_GATE)
    state = new_run_state("failed", "baseline", "same", {"java": "one", "model": "two"})
    state.status = RunStatus.FAILED_PHYSICS_GATE
    state.save(run_dir / "state.json")
    assert find_accepted_duplicate(tmp_path, "same", {"java": "one", "model": "two"}) is None


def test_legacy_duplicate_requires_portable_identity_and_every_source_hash(tmp_path: Path) -> None:
    run_dir = _write_state(tmp_path, "accepted", RunStatus.ACCEPTED)
    state = new_run_state("accepted", "baseline", "legacy-host-hash", {"java": "one", "model": "two"})
    state.status = RunStatus.ACCEPTED; state.save(run_dir / "state.json")
    historical = {"schema_version": "1.0", "workflow_mode": "m3_parameterized", "name": "baseline", "project_root": "..\\..", "run_root": "..\\runs", "source": {"java": "tools\\phase38\\main.java"}, "parameters": {"total_power": "40[W]"}, "execution": {"comsol_bin": "legacy\\comsol\\bin"}, "validation": {}, "regression": None}
    (run_dir / "resolved_config.json").write_text(json.dumps({"config": historical}), encoding="utf-8")
    current = {**historical, "project_root": "../..", "run_root": "../runs", "source": {"java": "tools/phase38/main.java"}, "execution": {"comsol_bin": "comsol/bin"}}
    identity = portable_config_identity(current)
    assert find_accepted_duplicate(tmp_path, "new-host-hash", {"java": "one", "model": "two"}, identity) is not None
    assert find_accepted_duplicate(tmp_path, "new-host-hash", {"java": "changed", "model": "two"}, identity) is None
    changed = {**current, "parameters": {"total_power": "80[W]"}}
    assert find_accepted_duplicate(tmp_path, "new-host-hash", {"java": "one", "model": "two"}, portable_config_identity(changed)) is None
