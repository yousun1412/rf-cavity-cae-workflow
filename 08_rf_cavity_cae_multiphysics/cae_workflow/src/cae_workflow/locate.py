from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class LocateError(ValueError):
    pass


def _artifact(path: Path, workflow_root: Path) -> dict[str, Any]:
    return {
        "relative_path": path.relative_to(workflow_root).as_posix(),
        "absolute_path": str(path.resolve()),
        "exists": path.exists(),
    }


def _resolve(reference: str | Path, run_root: Path) -> Path:
    raw = str(reference)
    candidate = Path(reference)
    if ".." in candidate.parts:
        raise LocateError(f"run reference may not contain '..': {reference}")
    root = run_root.resolve()
    if candidate.is_absolute():
        resolved = candidate.resolve()
    else:
        if len(candidate.parts) != 1 or candidate.name in {"", ".", ".."}:
            raise LocateError(f"run reference must be a run_id or a complete directory: {reference}")
        resolved = (root / candidate.name).resolve()
    if not resolved.is_relative_to(root):
        raise LocateError(f"run reference escapes selected run root: {raw}")
    if not resolved.is_dir() or not (resolved / "state.json").is_file():
        raise LocateError(f"run evidence was not found: {resolved}")
    return resolved


def _workflow_mode(run_dir: Path) -> str:
    try:
        payload = json.loads((run_dir / "state.json").read_text(encoding="utf-8"))
        return str(payload.get("workflow_mode", "m1_legacy")) if isinstance(payload, dict) else "m1_legacy"
    except (OSError, json.JSONDecodeError):
        return "m1_legacy"


def locate_run(reference: str | Path, run_root: Path, workflow_root: Path, diagnostic: bool = False) -> dict[str, Any]:
    root = workflow_root.resolve()
    run_dir = _resolve(reference, run_root)
    workflow_mode = _workflow_mode(run_dir)
    generated_name = "ComsolPhase38M3ParameterizedOuterLoop.java" if workflow_mode == "m3_parameterized" else "ComsolPhase38P13A2Fixed40WOuterLoop.java"
    results_dir = run_dir / "workspace" / "results"
    result_files = [
        {"name": name, **_artifact(results_dir / filename, root)}
        for name, filename in (
            ("iteration_status", "phase38_p13a2_iteration_status.csv"),
            ("loss_mapping_audit", "phase38_p13a2_loss_mapping_audit.csv"),
            ("qsh_audit", "phase38_p13a2_qsh_audit.csv"),
        )
    ]
    return {
        "run_id": run_dir.name,
        "diagnostic": diagnostic,
        "run_directory": _artifact(run_dir, root),
        "state": _artifact(run_dir / "state.json", root),
        "validation": _artifact(run_dir / "validation.json", root),
        "resolved_config": _artifact(run_dir / "resolved_config.json", root),
        "workspace": _artifact(run_dir / "workspace", root),
        "generated_java": _artifact(run_dir / "workspace" / "tools" / generated_name, root),
        "result_files": result_files,
        "parameter_audit": _artifact(results_dir / "phase38_m3_parameter_audit.csv", root),
        "console_log": _artifact(run_dir / "logs" / "comsolbatch.log", root),
        "report_markdown": _artifact(run_dir / "report" / "report.md", root),
        "report_html": _artifact(run_dir / "report" / "report.html", root),
    }
