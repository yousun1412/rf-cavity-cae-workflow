from __future__ import annotations

import json
import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import yaml

WORKFLOW_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = WORKFLOW_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from cae_workflow.config import WorkflowConfig, load_config
from cae_workflow.environment import ComsolEnvironment
from cae_workflow.hashing import sha256_json
from cae_workflow.run_query import RunRecord, find_accepted_duplicate
from cae_workflow.runner import _config_identity, source_hashes
from cae_workflow.state import load_state


JOB_DIRECTORY = "gui_jobs"
ACTIVE_STATUSES = {"SUBMITTED", "RUNNING"}
TERMINAL_STATUSES = {"SUCCEEDED", "FAILED"}
ACTIVE_LOCK_NAME = "active_job.lock"


class GuiJobError(RuntimeError):
    pass


class AcceptedDuplicateJobError(GuiJobError):
    def __init__(self, record: RunRecord):
        self.record = record
        super().__init__(
            "identical completed run already exists: "
            f"{record.state.run_id} ({getattr(record.state, 'status', 'unknown')})"
        )


class ActiveGuiJobError(GuiJobError):
    pass


@dataclass(frozen=True)
class ConfigPreflight:
    config_relative_path: str
    config: WorkflowConfig
    config_hash: str
    frozen_source_hashes: dict[str, str]
    accepted_duplicate: RunRecord | None


def job_root(workflow_root: Path) -> Path:
    return workflow_root / JOB_DIRECTORY


def active_lock_path(workflow_root: Path) -> Path:
    return job_root(workflow_root) / ACTIVE_LOCK_NAME


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_within(path: Path, root: Path) -> Path:
    resolved = path.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise GuiJobError(f"path escapes allowed root: {path}") from exc
    return resolved


def resolve_config_path(config_relative_path: str, workflow_root: Path) -> Path:
    candidate = Path(config_relative_path)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise GuiJobError("configuration path must be a relative path below configs/")
    if candidate.suffix.lower() not in {".yaml", ".yml"}:
        raise GuiJobError("configuration must be a YAML file")
    config_root = (workflow_root / "configs").resolve()
    resolved = _ensure_within(workflow_root / candidate, config_root)
    if not resolved.is_file():
        raise GuiJobError(f"configuration does not exist: {config_relative_path}")
    return resolved


def available_config_paths(workflow_root: Path) -> list[str]:
    config_root = (workflow_root / "configs").resolve()
    if not config_root.is_dir():
        return []
    paths = [
        _ensure_within(path, config_root).relative_to(workflow_root.resolve()).as_posix()
        for pattern in ("*.yaml", "*.yml")
        for path in config_root.rglob(pattern)
        if path.is_file()
    ]
    return sorted(set(paths))


def _parameter_slug(value: float) -> str:
    return f"{value:g}".replace("-", "neg").replace(".", "p")


def create_parameter_case_config(total_power_w: float, hconv_w_m2k: float, workflow_root: Path) -> str:
    if not (20.0 <= total_power_w <= 80.0):
        raise GuiJobError("total power must be within 20-80 W")
    if not (1000.0 <= hconv_w_m2k <= 4000.0):
        raise GuiJobError("convection coefficient must be within 1000-4000 W/(m^2*K)")
    base_path = workflow_root / "configs" / "m3_baseline_40w_h2000.yaml"
    if not base_path.is_file():
        raise GuiJobError("M3 parameterized base configuration is missing")
    relative = Path("configs") / "gui_cases" / f"m3_p{_parameter_slug(total_power_w)}_h{_parameter_slug(hconv_w_m2k)}.yaml"
    path = workflow_root / relative
    if not path.exists():
        payload = yaml.safe_load(base_path.read_text(encoding="utf-8"))
        payload["name"] = f"gui_p{_parameter_slug(total_power_w)}_h{_parameter_slug(hconv_w_m2k)}"
        payload["project_root"] = "../../.."
        payload["run_root"] = "../../runs"
        payload["parameters"]["total_power"] = f"{total_power_w:g}[W]"
        payload["parameters"]["convection_coefficient"] = f"{hconv_w_m2k:g}[W/(m^2*K)]"
        payload["regression"] = None
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
        temporary.replace(path)
    config = load_config(path)
    if abs(config.total_power_w - total_power_w) > 1e-12 or abs(config.hconv_w_m2k - hconv_w_m2k) > 1e-12:
        raise GuiJobError(f"existing GUI configuration has different parameters: {relative.as_posix()}")
    return relative.as_posix()


def config_preflight(config_relative_path: str, workflow_root: Path) -> ConfigPreflight:
    config_path = resolve_config_path(config_relative_path, workflow_root)
    config = load_config(config_path)
    config_hash = sha256_json(_config_identity(config))
    hashes = source_hashes(config)
    duplicate = find_accepted_duplicate(config.resolve_paths().run_root, config_hash, hashes, _config_identity(config))
    return ConfigPreflight(
        config_relative_path=config_path.relative_to(workflow_root.resolve()).as_posix(),
        config=config,
        config_hash=config_hash,
        frozen_source_hashes=hashes,
        accepted_duplicate=duplicate,
    )


def _job_path(job_id: str, workflow_root: Path) -> Path:
    if not job_id or any(char not in "0123456789abcdef-" for char in job_id):
        raise GuiJobError("invalid GUI job id")
    return job_root(workflow_root) / f"{job_id}.json"


def _write_job(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _read_lock(workflow_root: Path) -> dict[str, Any] | None:
    path = active_lock_path(workflow_root)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ActiveGuiJobError(f"invalid active GUI job lock: {path}") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("job_id"), str):
        raise ActiveGuiJobError(f"invalid active GUI job lock: {path}")
    return payload


def release_active_lock(job_id: str, workflow_root: Path) -> bool:
    path = active_lock_path(workflow_root)
    payload = _read_lock(workflow_root)
    if payload is None or payload["job_id"] != job_id:
        return False
    path.unlink()
    return True


def set_active_lock_worker_pid(job_id: str, worker_pid: int, workflow_root: Path) -> bool:
    path = active_lock_path(workflow_root)
    payload = _read_lock(workflow_root)
    if payload is None or payload["job_id"] != job_id:
        return False
    payload["worker_pid"] = worker_pid
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)
    return True


def _pid_is_running(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _recover_terminal_lock(workflow_root: Path) -> bool:
    payload = _read_lock(workflow_root)
    if payload is None:
        return False
    try:
        job = read_job(payload["job_id"], workflow_root)
    except GuiJobError:
        worker_pid = payload.get("worker_pid")
        if isinstance(worker_pid, int) and _pid_is_running(worker_pid):
            return False
        # Without a job record a worker cannot begin a new execution; a recorded
        # live worker PID remains the only reason to retain this lock.
        return release_active_lock(payload["job_id"], workflow_root)
    if job.get("status") not in TERMINAL_STATUSES:
        return False
    return release_active_lock(payload["job_id"], workflow_root)


def acquire_active_lock(job_id: str, workflow_root: Path) -> None:
    root = job_root(workflow_root)
    root.mkdir(parents=True, exist_ok=True)
    path = active_lock_path(workflow_root)
    payload = {"job_id": job_id, "created_at": _utc_now(), "worker_pid": None}
    for _ in range(2):
        try:
            descriptor = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if _recover_terminal_lock(workflow_root):
                continue
            existing = _read_lock(workflow_root)
            active_id = existing["job_id"] if existing else "unknown"
            raise ActiveGuiJobError(f"an active GUI job lock already exists: {active_id}")
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return
    raise ActiveGuiJobError("could not acquire GUI active job lock")


def read_job(job_id: str, workflow_root: Path) -> dict[str, Any]:
    path = _job_path(job_id, workflow_root)
    if not path.is_file():
        raise GuiJobError(f"GUI job does not exist: {job_id}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise GuiJobError(f"invalid GUI job record: {path}")
    return payload


def write_job(job_id: str, payload: dict[str, Any], workflow_root: Path) -> None:
    _write_job(_job_path(job_id, workflow_root), payload)


def list_jobs(workflow_root: Path) -> list[dict[str, Any]]:
    root = job_root(workflow_root)
    if not root.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in root.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise GuiJobError(f"invalid GUI job record: {path}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("job_id"), str):
            raise GuiJobError(f"invalid GUI job record: {path}")
        records.append(payload)
    return sorted(records, key=lambda record: (str(record.get("submitted_at", "")), str(record["job_id"])), reverse=True)


def active_jobs(workflow_root: Path) -> list[dict[str, Any]]:
    return [record for record in list_jobs(workflow_root) if record.get("status") in ACTIVE_STATUSES]


def final_run_state(job: dict[str, Any], workflow_root: Path) -> str | None:
    run_id = job.get("created_run_id") or job.get("matched_run_id")
    if not isinstance(run_id, str):
        return None
    path = workflow_root / "runs" / run_id / "state.json"
    return str(load_state(path).status) if path.is_file() else None


PopenFactory = Callable[..., subprocess.Popen]


def submit_job(
    config_relative_path: str,
    environment: ComsolEnvironment | None,
    confirmed: bool,
    workflow_root: Path,
    popen_factory: PopenFactory = subprocess.Popen,
) -> dict[str, Any]:
    if not confirmed:
        raise GuiJobError("explicit user confirmation is required before submission")
    if environment is None or not environment.found or environment.bin_directory is None:
        raise GuiJobError("COMSOL environment must be discovered before submission")

    job_id = str(uuid.uuid4())
    root = job_root(workflow_root)
    job_path = _job_path(job_id, workflow_root)
    stdout_path = root / f"{job_id}.stdout.log"
    stderr_path = root / f"{job_id}.stderr.log"
    acquire_active_lock(job_id, workflow_root)
    payload: dict[str, Any] | None = None
    try:
        # This is the final duplicate and activity check under the same atomic lock.
        preflight = config_preflight(config_relative_path, workflow_root)
        if preflight.accepted_duplicate is not None:
            raise AcceptedDuplicateJobError(preflight.accepted_duplicate)
        active = active_jobs(workflow_root)
        if active:
            raise ActiveGuiJobError(f"an active GUI job record already exists: {active[0]['job_id']}")
        payload = {
            "schema_version": "1.1",
            "job_id": job_id,
            "config_relative_path": preflight.config_relative_path,
            "config_hash": preflight.config_hash,
            "frozen_source_hashes": preflight.frozen_source_hashes,
            "discovered_comsol_bin": str(Path(environment.bin_directory).resolve()),
            "discovered_comsol_version": environment.version,
            "submitted_at": _utc_now(),
            "pid": None,
            "status": "SUBMITTED",
            "matched_run_id": None,
            "created_run_id": None,
            "stdout_relative_path": stdout_path.relative_to(workflow_root).as_posix(),
            "stderr_relative_path": stderr_path.relative_to(workflow_root).as_posix(),
            "error_summary": None,
        }
        _write_job(job_path, payload)
        command = [sys.executable, "-m", "gui.worker", "--job", str(job_path)]
        try:
            with stdout_path.open("w", encoding="utf-8") as stdout, stderr_path.open("w", encoding="utf-8") as stderr:
                popen_factory(command, cwd=str(workflow_root), stdout=stdout, stderr=stderr, shell=False)
        except Exception as exc:
            payload["status"] = "FAILED"
            payload["error_summary"] = f"WORKER_START_FAILED: {type(exc).__name__}: {exc}"
            _write_job(job_path, payload)
            release_active_lock(job_id, workflow_root)
            return payload
        # The worker owns lock release after it records a terminal status.
        return read_job(job_id, workflow_root)
    except Exception:
        release_active_lock(job_id, workflow_root)
        raise
