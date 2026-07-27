from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

WORKFLOW_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = WORKFLOW_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from cae_workflow.environment import discover_comsol
from cae_workflow.reporting import generate_reports
from cae_workflow.runner import DuplicateRunError, execute_baseline

from .jobs import (
    AcceptedDuplicateJobError,
    ConfigPreflight,
    GuiJobError,
    _job_path,
    config_preflight,
    read_job,
    release_active_lock,
    set_active_lock_worker_pid,
    write_job,
)


class IdentityChangedError(GuiJobError):
    pass


def _workflow_root_from_job(job_path: Path) -> Path:
    resolved = job_path.resolve()
    if resolved.parent.name != "gui_jobs" or resolved.suffix != ".json":
        raise GuiJobError("worker job path must be a JSON record under gui_jobs/")
    return resolved.parent.parent


def _identity_changed(payload: dict, preflight: ConfigPreflight, environment) -> list[str]:
    changed: list[str] = []
    if payload.get("config_hash") != preflight.config_hash:
        changed.append("config_hash")
    if payload.get("frozen_source_hashes") != preflight.frozen_source_hashes:
        changed.append("frozen_source_hashes")
    current_bin = str(Path(environment.bin_directory).resolve()) if environment.found and environment.bin_directory else None
    if payload.get("discovered_comsol_bin") != current_bin:
        changed.append("discovered_comsol_bin")
    if payload.get("discovered_comsol_version") != environment.version:
        changed.append("discovered_comsol_version")
    return changed


def _verify_submission_identity(payload: dict, workflow_root: Path):
    config_relative_path = payload.get("config_relative_path")
    if not isinstance(config_relative_path, str):
        raise GuiJobError("GUI job lacks config_relative_path")
    preflight = config_preflight(config_relative_path, workflow_root)
    environment = discover_comsol(project_config=workflow_root / config_relative_path)
    changed = _identity_changed(payload, preflight, environment)
    if changed:
        raise IdentityChangedError("IDENTITY_CHANGED: " + ", ".join(changed))
    if preflight.accepted_duplicate is not None:
        raise AcceptedDuplicateJobError(preflight.accepted_duplicate)
    if not environment.found or environment.bin_directory is None:
        raise GuiJobError("COMSOL environment was not found in worker")
    return preflight.config, environment


def run_job(job_path: Path) -> int:
    workflow_root = _workflow_root_from_job(job_path)
    job_id = job_path.stem
    if _job_path(job_id, workflow_root) != job_path.resolve():
        raise GuiJobError("worker job path escaped gui_jobs/")
    payload = read_job(job_id, workflow_root)
    payload["status"] = "RUNNING"
    payload["pid"] = os.getpid()
    write_job(job_id, payload, workflow_root)
    set_active_lock_worker_pid(job_id, os.getpid(), workflow_root)
    try:
        config, environment = _verify_submission_identity(payload, workflow_root)
        run_dir, state = execute_baseline(config, comsol_bin_override=Path(environment.bin_directory))
        payload["created_run_id"] = state.run_id
        generate_reports(run_dir)
        payload["status"] = "SUCCEEDED"
        payload["error_summary"] = None
        write_job(job_id, payload, workflow_root)
        print(f"GUI_JOB_COMPLETED job_id={job_id} run_id={state.run_id} run_status={state.status}")
        return 0
    except (DuplicateRunError, AcceptedDuplicateJobError) as exc:
        payload["status"] = "FAILED"
        payload["matched_run_id"] = exc.record.state.run_id
        payload["error_summary"] = f"{type(exc).__name__}: {exc}"
        write_job(job_id, payload, workflow_root)
        print(f"GUI_JOB_FAILED job_id={job_id} error={payload['error_summary']}")
        return 2
    except Exception as exc:
        payload["status"] = "FAILED"
        payload["error_summary"] = f"{type(exc).__name__}: {exc}"
        write_job(job_id, payload, workflow_root)
        print(f"GUI_JOB_FAILED job_id={job_id} error={payload['error_summary']}")
        return 2
    finally:
        release_active_lock(job_id, workflow_root)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RF cavity GUI single-run worker")
    parser.add_argument("--job", required=True, type=Path)
    args = parser.parse_args(argv)
    return run_job(args.job)


if __name__ == "__main__":
    raise SystemExit(main())
