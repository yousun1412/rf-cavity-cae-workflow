from __future__ import annotations

import inspect
import json
import hashlib
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from cae_workflow.environment import ComsolEnvironment
from cae_workflow.config import load_config
from cae_workflow.state import RunStatus, new_run_state
from gui import jobs, worker


ROOT = Path(__file__).resolve().parents[1]


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "workflow"
    (root / "configs").mkdir(parents=True)
    (root / "configs" / "case.yaml").write_text("schema_version: '1'\n", encoding="utf-8")
    return root


def _environment() -> ComsolEnvironment:
    return ComsolEnvironment(True, "test", "Windows", "bin", "batch", "compile", ("batch", "-version"), "6.4", (), False)


def _preflight(root: Path, duplicate=None) -> jobs.ConfigPreflight:
    config = SimpleNamespace(
        workflow_mode="m3_parameterized",
        total_power_w=40.0,
        hconv_w_m2k=2000.0,
        parameters=SimpleNamespace(max_outer_iterations=5),
    )
    return jobs.ConfigPreflight("configs/case.yaml", config, "config-hash", {"java": "a", "cold_rf_model": "b", "thermal_structural_model": "c"}, duplicate)


class _FakePopen:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, command: list[str], **kwargs):
        self.calls.append((command, kwargs))
        return SimpleNamespace(pid=1234)


def test_config_escape_is_rejected(tmp_path: Path) -> None:
    root = _root(tmp_path)
    with pytest.raises(jobs.GuiJobError):
        jobs.resolve_config_path("../outside.yaml", root)
    with pytest.raises(jobs.GuiJobError):
        jobs.resolve_config_path("C:/outside.yaml", root)


def test_submission_requires_confirmation_and_discovered_comsol(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    monkeypatch.setattr(jobs, "config_preflight", lambda *_args: _preflight(root))
    with pytest.raises(jobs.GuiJobError, match="confirmation"):
        jobs.submit_job("configs/case.yaml", _environment(), False, root)
    with pytest.raises(jobs.GuiJobError, match="COMSOL"):
        jobs.submit_job("configs/case.yaml", None, True, root)
    assert not jobs.job_root(root).exists()


def test_accepted_duplicate_cannot_be_submitted(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    duplicate = SimpleNamespace(state=SimpleNamespace(run_id="accepted-run"), run_dir=root / "runs" / "accepted-run")
    monkeypatch.setattr(jobs, "config_preflight", lambda *_args: _preflight(root, duplicate))
    with pytest.raises(jobs.AcceptedDuplicateJobError, match="accepted-run"):
        jobs.submit_job("configs/case.yaml", _environment(), True, root)
    assert not list(jobs.job_root(root).glob("*.json"))
    assert not jobs.active_lock_path(root).exists()


def test_existing_accepted_m3_configuration_is_detected_read_only() -> None:
    if not (ROOT / "runs").is_dir() or not (ROOT.parent / "models").is_dir():
        pytest.skip("requires optional local accepted run and model assets")
    preflight = jobs.config_preflight("configs/m3_baseline_40w_h2000.yaml", ROOT)
    assert preflight.accepted_duplicate is not None
    assert preflight.accepted_duplicate.state.run_id == "20260727_155647_m3_baseline_40w_h2000_9fd09051"


def test_fake_worker_submission_is_safe_and_duplicate_click_is_blocked(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    monkeypatch.setattr(jobs, "config_preflight", lambda *_args: _preflight(root))
    fake_popen = _FakePopen()
    job = jobs.submit_job("configs/case.yaml", _environment(), True, root, popen_factory=fake_popen)
    assert job["status"] == "SUBMITTED"
    assert job["config_hash"] == "config-hash"
    assert job["frozen_source_hashes"] == {"java": "a", "cold_rf_model": "b", "thermal_structural_model": "c"}
    assert job["discovered_comsol_version"] == "6.4"
    assert job["discovered_comsol_bin"]
    assert (jobs.job_root(root) / f"{job['job_id']}.stdout.log").is_file()
    assert (jobs.job_root(root) / f"{job['job_id']}.stderr.log").is_file()
    assert fake_popen.calls[0][0][1:3] == ["-m", "gui.worker"]
    assert fake_popen.calls[0][1]["shell"] is False
    assert jobs.active_lock_path(root).is_file()
    with pytest.raises(jobs.ActiveGuiJobError):
        jobs.submit_job("configs/case.yaml", _environment(), True, root, popen_factory=fake_popen)
    assert len(fake_popen.calls) == 1


def test_worker_failure_is_persistent_and_reloads_after_gui_restart(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    job_id = "123e4567-e89b-12d3-a456-426614174000"
    payload = {
        "job_id": job_id,
        "config_relative_path": "configs/case.yaml",
        "status": "SUBMITTED",
        "created_run_id": None,
        "matched_run_id": None,
    }
    jobs.write_job(job_id, payload, root)
    jobs.acquire_active_lock(job_id, root)
    monkeypatch.setattr(worker, "_verify_submission_identity", lambda *_args: (_ for _ in ()).throw(RuntimeError("fake worker failure")))
    assert worker.run_job(jobs.job_root(root) / f"{job_id}.json") == 2
    reloaded = jobs.read_job(job_id, root)
    assert reloaded["status"] == "FAILED"
    assert "fake worker failure" in reloaded["error_summary"]
    assert jobs.list_jobs(root)[0]["job_id"] == job_id
    assert not jobs.active_lock_path(root).exists()


def test_final_run_state_is_authoritative_over_worker_success(tmp_path: Path) -> None:
    root = _root(tmp_path)
    run_dir = root / "runs" / "run-from-worker"
    state = new_run_state("run-from-worker", "case", "hash", {})
    state.status = RunStatus.FAILED_PHYSICS_GATE
    state.save(run_dir / "state.json")
    job = {"status": "SUCCEEDED", "created_run_id": "run-from-worker"}
    assert jobs.final_run_state(job, root) == "FAILED_PHYSICS_GATE"


def test_gui_page_is_not_the_worker_and_has_no_force_cancel_or_delete_controls() -> None:
    app = (ROOT / "gui" / "app.py").read_text(encoding="utf-8")
    assert "execute_baseline" not in app
    assert "提交单工况" in app
    for retained_page in ("首页", "COMSOL环境", "历史工况", "工况详情", "文件定位", "报告预览"):
        assert retained_page in app
    for forbidden in ('st.button("force"', "取消任务", "暂停任务", "删除任务", "shell=True"):
        assert forbidden not in app
    worker_source = inspect.getsource(jobs.submit_job)
    assert "shell=False" in worker_source


def test_no_sqlite_dependency_for_job_records(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    monkeypatch.setattr(jobs, "config_preflight", lambda *_args: _preflight(root))
    fake_popen = _FakePopen()
    jobs.submit_job("configs/case.yaml", _environment(), True, root, popen_factory=fake_popen)
    assert not (root / "registry").exists()


def test_gui_parameter_case_generates_an_independent_unknown_baseline_config(tmp_path: Path) -> None:
    root = _root(tmp_path)
    shutil.copy2(ROOT / "configs" / "m3_baseline_40w_h2000.yaml", root / "configs" / "m3_baseline_40w_h2000.yaml")
    relative = jobs.create_parameter_case_config(60.0, 3000.0, root)
    assert relative == "configs/gui_cases/m3_p60_h3000.yaml"
    generated = load_config(root / relative)
    assert generated.total_power_w == 60.0
    assert generated.hconv_w_m2k == 3000.0
    assert generated.regression is None
    assert generated.config_path.read_text(encoding="utf-8")


def _worker_payload(job_id: str, root: Path) -> tuple[dict, ComsolEnvironment]:
    comsol_bin = root / "comsol-bin"
    environment = ComsolEnvironment(True, "test", "Windows", str(comsol_bin), "batch", "compile", ("batch", "-version"), "6.4", (), False)
    return {
        "job_id": job_id,
        "config_relative_path": "configs/case.yaml",
        "config_hash": "config-hash",
        "frozen_source_hashes": {"java": "a", "cold_rf_model": "b", "thermal_structural_model": "c"},
        "discovered_comsol_bin": str(comsol_bin.resolve()),
        "discovered_comsol_version": "6.4",
        "status": "SUBMITTED",
        "created_run_id": None,
        "matched_run_id": None,
    }, environment


@pytest.mark.parametrize(
    ("changed_field", "replacement"),
    [
        ("config_hash", "different-config-hash"),
        ("frozen_source_hashes", {"java": "changed", "cold_rf_model": "b", "thermal_structural_model": "c"}),
    ],
)
def test_worker_rejects_changed_config_or_frozen_source_before_execute(tmp_path: Path, monkeypatch, changed_field: str, replacement) -> None:
    root = _root(tmp_path)
    job_id = "223e4567-e89b-12d3-a456-426614174000"
    payload, environment = _worker_payload(job_id, root)
    payload[changed_field] = replacement
    jobs.write_job(job_id, payload, root)
    jobs.acquire_active_lock(job_id, root)
    monkeypatch.setattr(worker, "config_preflight", lambda *_args: _preflight(root))
    monkeypatch.setattr(worker, "discover_comsol", lambda **_kwargs: environment)
    executed = {"count": 0}
    monkeypatch.setattr(worker, "execute_baseline", lambda *_args, **_kwargs: executed.__setitem__("count", executed["count"] + 1))
    assert worker.run_job(jobs.job_root(root) / f"{job_id}.json") == 2
    result = jobs.read_job(job_id, root)
    assert result["status"] == "FAILED"
    assert result["error_summary"].startswith("IdentityChangedError: IDENTITY_CHANGED:")
    assert changed_field in result["error_summary"]
    assert executed["count"] == 0
    assert not (root / "runs").exists()
    assert not jobs.active_lock_path(root).exists()


@pytest.mark.parametrize("changed_artifact", ["config", "source"])
def test_worker_rehashes_modified_submitted_artifacts_before_execute(tmp_path: Path, monkeypatch, changed_artifact: str) -> None:
    root = _root(tmp_path)
    source = root / "frozen.java"
    source.write_text("source-before", encoding="utf-8")
    config_file = root / "configs" / "case.yaml"

    def dynamic_preflight(*_args) -> jobs.ConfigPreflight:
        config_hash = hashlib.sha256(config_file.read_bytes()).hexdigest()
        source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        return jobs.ConfigPreflight(
            "configs/case.yaml",
            _preflight(root).config,
            config_hash,
            {"java": source_hash, "cold_rf_model": "b", "thermal_structural_model": "c"},
            None,
        )

    job_id = "273e4567-e89b-12d3-a456-426614174000"
    submitted = dynamic_preflight()
    _unused, environment = _worker_payload(job_id, root)
    payload = {
        "job_id": job_id,
        "config_relative_path": "configs/case.yaml",
        "config_hash": submitted.config_hash,
        "frozen_source_hashes": submitted.frozen_source_hashes,
        "discovered_comsol_bin": str(Path(environment.bin_directory).resolve()),
        "discovered_comsol_version": environment.version,
        "status": "SUBMITTED",
    }
    jobs.write_job(job_id, payload, root)
    jobs.acquire_active_lock(job_id, root)
    if changed_artifact == "config":
        config_file.write_text("schema_version: 'changed'\n", encoding="utf-8")
    else:
        source.write_text("source-after", encoding="utf-8")
    monkeypatch.setattr(worker, "config_preflight", dynamic_preflight)
    monkeypatch.setattr(worker, "discover_comsol", lambda **_kwargs: environment)
    executed = {"count": 0}
    monkeypatch.setattr(worker, "execute_baseline", lambda *_args, **_kwargs: executed.__setitem__("count", executed["count"] + 1))
    assert worker.run_job(jobs.job_root(root) / f"{job_id}.json") == 2
    failed = jobs.read_job(job_id, root)
    assert "IDENTITY_CHANGED" in failed["error_summary"]
    assert executed["count"] == 0
    assert not (root / "runs").exists()


@pytest.mark.parametrize(
    ("bin_value", "version"),
    [("other-bin", "6.4"), ("comsol-bin", "6.5")],
)
def test_worker_rejects_changed_comsol_identity_before_execute(tmp_path: Path, monkeypatch, bin_value: str, version: str) -> None:
    root = _root(tmp_path)
    job_id = "323e4567-e89b-12d3-a456-426614174000"
    payload, _environment_at_submit = _worker_payload(job_id, root)
    current = ComsolEnvironment(True, "test", "Windows", str(root / bin_value), "batch", "compile", ("batch", "-version"), version, (), False)
    jobs.write_job(job_id, payload, root)
    jobs.acquire_active_lock(job_id, root)
    monkeypatch.setattr(worker, "config_preflight", lambda *_args: _preflight(root))
    monkeypatch.setattr(worker, "discover_comsol", lambda **_kwargs: current)
    executed = {"count": 0}
    monkeypatch.setattr(worker, "execute_baseline", lambda *_args, **_kwargs: executed.__setitem__("count", executed["count"] + 1))
    assert worker.run_job(jobs.job_root(root) / f"{job_id}.json") == 2
    result = jobs.read_job(job_id, root)
    assert "IDENTITY_CHANGED" in result["error_summary"]
    assert executed["count"] == 0
    assert not jobs.active_lock_path(root).exists()


def test_popen_failure_marks_job_failed_releases_lock_and_allows_later_submission(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    monkeypatch.setattr(jobs, "config_preflight", lambda *_args: _preflight(root))

    def failing_popen(*_args, **_kwargs):
        raise OSError("fake process start failure")

    failed = jobs.submit_job("configs/case.yaml", _environment(), True, root, popen_factory=failing_popen)
    assert failed["status"] == "FAILED"
    assert "WORKER_START_FAILED: OSError: fake process start failure" == failed["error_summary"]
    assert not jobs.active_lock_path(root).exists()
    next_popen = _FakePopen()
    submitted = jobs.submit_job("configs/case.yaml", _environment(), True, root, popen_factory=next_popen)
    assert submitted["status"] == "SUBMITTED"
    assert len(next_popen.calls) == 1


def test_atomic_lock_allows_only_one_concurrent_submission(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    monkeypatch.setattr(jobs, "config_preflight", lambda *_args: _preflight(root))
    fake_popen = _FakePopen()
    barrier = threading.Barrier(2)

    def submit_once() -> str:
        barrier.wait()
        try:
            return jobs.submit_job("configs/case.yaml", _environment(), True, root, popen_factory=fake_popen)["status"]
        except jobs.ActiveGuiJobError:
            return "LOCKED"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _index: submit_once(), range(2)))
    assert sorted(results) == ["LOCKED", "SUBMITTED"]
    assert len(fake_popen.calls) == 1
    assert len(jobs.active_jobs(root)) == 1


def test_worker_success_releases_its_own_lock_and_cannot_release_another_jobs_lock(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    job_id = "423e4567-e89b-12d3-a456-426614174000"
    payload, environment = _worker_payload(job_id, root)
    jobs.write_job(job_id, payload, root)
    jobs.acquire_active_lock(job_id, root)
    monkeypatch.setattr(worker, "_verify_submission_identity", lambda *_args: (SimpleNamespace(), environment))
    state = new_run_state("fake-run", "case", "hash", {})
    state.status = RunStatus.FAILED_PHYSICS_GATE
    monkeypatch.setattr(worker, "execute_baseline", lambda *_args, **_kwargs: (root / "runs" / "fake-run", state))
    monkeypatch.setattr(worker, "generate_reports", lambda *_args: None)
    assert worker.run_job(jobs.job_root(root) / f"{job_id}.json") == 0
    assert jobs.read_job(job_id, root)["status"] == "SUCCEEDED"
    assert not jobs.active_lock_path(root).exists()

    jobs.acquire_active_lock(job_id, root)
    assert jobs.release_active_lock("523e4567-e89b-12d3-a456-426614174000", root) is False
    assert jobs.active_lock_path(root).is_file()
    assert jobs.release_active_lock(job_id, root) is True


def test_terminal_and_missing_job_locks_can_be_recovered_without_touching_live_worker(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    terminal_id = "623e4567-e89b-12d3-a456-426614174000"
    jobs.write_job(terminal_id, {"job_id": terminal_id, "status": "FAILED"}, root)
    jobs.acquire_active_lock(terminal_id, root)
    replacement_id = "723e4567-e89b-12d3-a456-426614174000"
    jobs.acquire_active_lock(replacement_id, root)
    assert jobs._read_lock(root)["job_id"] == replacement_id
    assert jobs.release_active_lock(replacement_id, root)

    missing_id = "823e4567-e89b-12d3-a456-426614174000"
    jobs.acquire_active_lock(missing_id, root)
    monkeypatch.setattr(jobs, "_pid_is_running", lambda _pid: False)
    next_id = "923e4567-e89b-12d3-a456-426614174000"
    jobs.acquire_active_lock(next_id, root)
    assert jobs._read_lock(root)["job_id"] == next_id
    assert jobs.release_active_lock(next_id, root)
