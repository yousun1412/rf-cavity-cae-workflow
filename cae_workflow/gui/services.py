from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


WORKFLOW_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = WORKFLOW_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from cae_workflow.environment import ComsolEnvironment, discover_comsol
from cae_workflow.locate import locate_run
from cae_workflow.run_query import list_runs, resolve_run_reference
from cae_workflow.state import RunState, load_state
from gui import jobs


UNAVAILABLE = "不可用"


@dataclass(frozen=True)
class RunView:
    run_id: str
    status: str
    created_at: str
    updated_at: str
    workflow_mode: str
    requested_power_w: float | None
    requested_h_w_m2k: float | None
    max_delta_temperature_k: float | None
    max_displacement_um: float | None
    detuning_khz: float | None
    config_hash_short: str


def _value(mapping: dict[str, Any], name: str) -> float | None:
    value = mapping.get(name)
    return float(value) if isinstance(value, (int, float)) else None


def view_from_state(state: RunState) -> RunView:
    return RunView(
        run_id=state.run_id,
        status=str(state.status),
        created_at=state.created_at,
        updated_at=state.updated_at,
        workflow_mode=state.workflow_mode,
        requested_power_w=_value(state.parameterization, "requested_power_W"),
        requested_h_w_m2k=_value(state.parameterization, "requested_h_W_m2K"),
        max_delta_temperature_k=_value(state.metrics, "max_delta_temperature_k"),
        max_displacement_um=_value(state.metrics, "max_displacement_um"),
        detuning_khz=_value(state.metrics, "detuning_khz"),
        config_hash_short=state.config_hash[:12],
    )


def formal_runs(workflow_root: Path = WORKFLOW_ROOT) -> list[RunView]:
    return [view_from_state(record.state) for record in list_runs(workflow_root / "runs")]


def overview(workflow_root: Path = WORKFLOW_ROOT) -> dict[str, int]:
    runs = formal_runs(workflow_root)
    return {
        "formal_run_count": len(runs),
        "accepted_count": sum(run.status == "ACCEPTED" for run in runs),
        "failed_count": sum(run.status.startswith("FAILED") or run.status == "PHYSICS_VALID_BUT_REGRESSION_DRIFT" for run in runs),
    }


def read_validation(run_dir: Path) -> dict[str, Any] | None:
    path = run_dir / "validation.json"
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload if isinstance(payload, dict) else None


def run_detail(run_id: str, workflow_root: Path = WORKFLOW_ROOT) -> dict[str, Any]:
    run_dir = resolve_run_reference(run_id, workflow_root / "runs")
    state = load_state(run_dir / "state.json")
    return {
        "run_directory": run_dir,
        "state": state,
        "validation": read_validation(run_dir),
    }


def locate_evidence(run_id: str, workflow_root: Path = WORKFLOW_ROOT) -> dict[str, Any]:
    return locate_run(run_id, workflow_root / "runs", workflow_root)


def report_html_text(run_id: str, workflow_root: Path = WORKFLOW_ROOT) -> tuple[Path, str | None]:
    run_dir = resolve_run_reference(run_id, workflow_root / "runs")
    path = run_dir / "report" / "report.html"
    return path, path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None


def check_comsol_environment(workflow_root: Path = WORKFLOW_ROOT) -> ComsolEnvironment:
    return discover_comsol(project_config=workflow_root / "configs" / "baseline_40w.yaml")


def launchable_configs(workflow_root: Path = WORKFLOW_ROOT) -> list[str]:
    return jobs.available_config_paths(workflow_root)


def launch_preflight(config_relative_path: str, workflow_root: Path = WORKFLOW_ROOT) -> jobs.ConfigPreflight:
    return jobs.config_preflight(config_relative_path, workflow_root)


def check_launch_environment(config_relative_path: str, workflow_root: Path = WORKFLOW_ROOT) -> ComsolEnvironment:
    config_path = jobs.resolve_config_path(config_relative_path, workflow_root)
    return discover_comsol(project_config=config_path)


def submit_single_run(
    config_relative_path: str,
    environment: ComsolEnvironment | None,
    confirmed: bool,
    workflow_root: Path = WORKFLOW_ROOT,
) -> dict[str, Any]:
    return jobs.submit_job(config_relative_path, environment, confirmed, workflow_root)


def submit_new_parameter_run(
    total_power_w: float,
    hconv_w_m2k: float,
    environment: ComsolEnvironment | None,
    confirmed: bool,
    workflow_root: Path = WORKFLOW_ROOT,
) -> dict[str, Any]:
    config_relative_path = jobs.create_parameter_case_config(total_power_w, hconv_w_m2k, workflow_root)
    return jobs.submit_job(config_relative_path, environment, confirmed, workflow_root)


def gui_jobs(workflow_root: Path = WORKFLOW_ROOT) -> list[dict[str, Any]]:
    return jobs.list_jobs(workflow_root)


def gui_job_final_state(job: dict[str, Any], workflow_root: Path = WORKFLOW_ROOT) -> str | None:
    return jobs.final_run_state(job, workflow_root)


def display_value(value: object, suffix: str = "") -> str:
    if value is None:
        return UNAVAILABLE
    return f"{value}{suffix}"
