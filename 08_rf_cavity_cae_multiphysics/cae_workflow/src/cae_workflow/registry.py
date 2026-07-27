from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .state import RunState, load_state


SCHEMA_VERSION = "1.1"


class RegistryError(ValueError):
    pass


def _workflow_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _runs_root(workflow_root: Path) -> Path:
    return workflow_root / "runs"


def _relative_path(path: Path, root: Path) -> str | None:
    return path.relative_to(root).as_posix() if path.is_file() else None


def _relative_directory(path: Path, root: Path) -> str | None:
    return path.relative_to(root).as_posix() if path.is_dir() else None


def _real(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise RegistryError(f"expected numeric run evidence value, got {value!r}") from exc


def _load_validation(run_id: str, path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RegistryError(f"cannot parse validation evidence for run {run_id}: {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RegistryError(f"validation evidence for run {run_id} is not a JSON object: {path}")
    return data


def _state_for_run(run_dir: Path) -> RunState:
    try:
        return load_state(run_dir / "state.json")
    except Exception as exc:
        raise RegistryError(f"cannot parse state evidence for run {run_dir.name}: {run_dir / 'state.json'}: {exc}") from exc


def _create_schema(connection: sqlite3.Connection) -> None:
    connection.executescript(
        """
        PRAGMA foreign_keys=ON;
        CREATE TABLE metadata (
            schema_version TEXT NOT NULL,
            generated_at TEXT NOT NULL,
            source_root TEXT NOT NULL,
            indexed_run_count INTEGER NOT NULL
        );
        CREATE TABLE runs (
            run_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            status TEXT NOT NULL,
            workflow_mode TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            config_hash TEXT NOT NULL,
            java_hash TEXT NOT NULL,
            cold_rf_model_hash TEXT NOT NULL,
            thermal_structural_model_hash TEXT NOT NULL,
            m3_template_hash TEXT,
            requested_power_W REAL,
            requested_h_W_m2K REAL,
            iteration INTEGER,
            max_delta_temperature_K REAL,
            max_displacement_um REAL,
            detuning_kHz REAL,
            mode_correlation REAL,
            thermal_balance_error REAL,
            qsh_total REAL,
            physics_passed INTEGER,
            regression_passed INTEGER,
            report_md_relative_path TEXT,
            report_html_relative_path TEXT,
            run_relative_path TEXT NOT NULL,
            state_relative_path TEXT NOT NULL,
            validation_relative_path TEXT,
            resolved_config_relative_path TEXT,
            workspace_relative_path TEXT,
            generated_source_relative_path TEXT,
            results_relative_path TEXT,
            parameter_audit_relative_path TEXT,
            logs_relative_path TEXT
        );
        CREATE TABLE gates (
            run_id TEXT NOT NULL REFERENCES runs(run_id),
            gate_group TEXT NOT NULL CHECK(gate_group IN ('physics', 'regression')),
            gate_order INTEGER NOT NULL,
            name TEXT NOT NULL,
            passed INTEGER NOT NULL,
            severity TEXT,
            actual TEXT,
            expected TEXT,
            PRIMARY KEY(run_id, gate_group, gate_order)
        );
        CREATE INDEX idx_runs_status_created ON runs(status, created_at DESC, run_id DESC);
        CREATE INDEX idx_runs_workflow_created ON runs(workflow_mode, created_at DESC, run_id DESC);
        """
    )


def _insert_run(connection: sqlite3.Connection, root: Path, run_dir: Path) -> None:
    state = _state_for_run(run_dir)
    validation = _load_validation(state.run_id, run_dir / "validation.json")
    metrics = state.metrics
    parameterization = state.parameterization
    source_name = (
        "ComsolPhase38M3ParameterizedOuterLoop.java"
        if state.workflow_mode == "m3_parameterized"
        else "ComsolPhase38P13A2Fixed40WOuterLoop.java"
    )
    connection.execute(
        """
        INSERT INTO runs VALUES (
          :run_id,:name,:status,:workflow_mode,:created_at,:updated_at,:config_hash,
          :java_hash,:cold_hash,:thermal_hash,:template_hash,:power,:hconv,:iteration,
          :delta_t,:displacement,:detuning,:correlation,:balance,:qsh,:physics,:regression,
          :report_md,:report_html,:run_path,:state_path,:validation_path,:resolved_config_path,
          :workspace_path,:generated_source_path,:results_path,:parameter_audit_path,:logs_path
        )
        """,
        {
            "run_id": state.run_id,
            "name": state.name,
            "status": str(state.status),
            "workflow_mode": state.workflow_mode,
            "created_at": state.created_at,
            "updated_at": state.updated_at,
            "config_hash": state.config_hash,
            "java_hash": state.source_hashes.get("java", ""),
            "cold_hash": state.source_hashes.get("cold_rf_model", ""),
            "thermal_hash": state.source_hashes.get("thermal_structural_model", ""),
            "template_hash": state.source_hashes.get("m3_template"),
            "power": _real(parameterization.get("requested_power_W")),
            "hconv": _real(parameterization.get("requested_h_W_m2K")),
            "iteration": metrics.get("iteration"),
            "delta_t": _real(metrics.get("max_delta_temperature_k")),
            "displacement": _real(metrics.get("max_displacement_um")),
            "detuning": _real(metrics.get("detuning_khz")),
            "correlation": _real(metrics.get("mode_correlation")),
            "balance": _real(metrics.get("power_balance_relative_error")),
            "qsh": _real(metrics.get("qsh_total")),
            "physics": None if validation is None else int(bool(validation.get("physics_passed"))),
            "regression": (
                None
                if validation is None or validation.get("regression_passed") is None
                else int(bool(validation.get("regression_passed")))
            ),
            "report_md": _relative_path(run_dir / "report" / "report.md", root),
            "report_html": _relative_path(run_dir / "report" / "report.html", root),
            "run_path": run_dir.relative_to(root).as_posix(),
            "state_path": _relative_path(run_dir / "state.json", root),
            "validation_path": _relative_path(run_dir / "validation.json", root),
            "resolved_config_path": _relative_path(run_dir / "resolved_config.json", root),
            "workspace_path": _relative_directory(run_dir / "workspace", root),
            "generated_source_path": _relative_path(run_dir / "workspace" / "tools" / source_name, root),
            "results_path": _relative_directory(run_dir / "workspace" / "results", root),
            "parameter_audit_path": _relative_path(run_dir / "workspace" / "results" / "phase38_m3_parameter_audit.csv", root) if state.workflow_mode == "m3_parameterized" else None,
            "logs_path": _relative_directory(run_dir / "logs", root),
        },
    )
    if validation is None:
        return
    for group, key in (("physics", "physics_gates"), ("regression", "regression_gates")):
        gates = validation.get(key, [])
        if not isinstance(gates, list):
            raise RegistryError(f"gate evidence for run {state.run_id} is not a list: {key}")
        for order, gate in enumerate(gates):
            if not isinstance(gate, dict):
                raise RegistryError(f"gate evidence for run {state.run_id} is not an object: {key}[{order}]")
            connection.execute(
                "INSERT INTO gates VALUES (?,?,?,?,?,?,?,?)",
                (
                    state.run_id,
                    group,
                    order,
                    str(gate.get("name", "")),
                    int(bool(gate.get("passed"))),
                    gate.get("severity"),
                    gate.get("actual"),
                    gate.get("expected"),
                ),
            )


def _verify(connection: sqlite3.Connection) -> None:
    integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
    if integrity != "ok":
        raise RegistryError(f"SQLite integrity_check failed: {integrity}")
    foreign = connection.execute("PRAGMA foreign_key_check").fetchall()
    if foreign:
        raise RegistryError(f"SQLite foreign_key_check failed: {foreign}")


def build_registry(output_path: Path, replace: bool = False, workflow_root: Path | None = None) -> dict[str, Any]:
    root = (workflow_root or _workflow_root()).resolve()
    if output_path.is_absolute() or ".." in output_path.parts:
        raise RegistryError("registry output must be a relative path within the workflow root")
    output = (root / output_path).resolve()
    if not output.is_relative_to(root):
        raise RegistryError("registry output escapes the workflow root")
    if output.exists() and not replace:
        raise RegistryError(f"registry output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{output.stem}.", suffix=".sqlite", dir=output.parent)
    os.close(descriptor)
    temporary = Path(temporary_name)
    try:
        connection = sqlite3.connect(temporary)
        try:
            _create_schema(connection)
            run_dirs = sorted(
                (child for child in _runs_root(root).iterdir() if child.is_dir() and (child / "state.json").is_file()),
                key=lambda path: path.name,
            )
            with connection:
                for run_dir in run_dirs:
                    _insert_run(connection, root, run_dir)
                connection.execute(
                    "INSERT INTO metadata VALUES (?,?,?,?)",
                    (SCHEMA_VERSION, datetime.now(timezone.utc).isoformat(), "runs", len(run_dirs)),
                )
            _verify(connection)
        finally:
            connection.close()
        os.replace(temporary, output)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return registry_stats(output)


def _readonly_connection(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise RegistryError(f"registry database does not exist: {path}")
    connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def registry_stats(path: Path) -> dict[str, Any]:
    connection = _readonly_connection(path)
    try:
        metadata = connection.execute("SELECT * FROM metadata").fetchone()
        if metadata is None:
            raise RegistryError("registry metadata is missing")
        statuses = connection.execute("SELECT status, COUNT(*) AS count FROM runs GROUP BY status ORDER BY status").fetchall()
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        foreign = connection.execute("PRAGMA foreign_key_check").fetchall()
        return {
            "metadata": dict(metadata),
            "status_counts": {row["status"]: row["count"] for row in statuses},
            "integrity_check": integrity,
            "foreign_key_check": [tuple(row) for row in foreign],
        }
    finally:
        connection.close()


def list_registry_runs(path: Path, status: str | None = None, workflow_mode: str | None = None) -> list[dict[str, Any]]:
    clauses: list[str] = []
    parameters: list[str] = []
    if status is not None:
        clauses.append("status = ?")
        parameters.append(status)
    if workflow_mode is not None:
        clauses.append("workflow_mode = ?")
        parameters.append(workflow_mode)
    query = "SELECT run_id,status,requested_power_W,requested_h_W_m2K,max_delta_temperature_K,max_displacement_um,detuning_kHz,updated_at,workflow_mode FROM runs"
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC, run_id DESC"
    connection = _readonly_connection(path)
    try:
        return [dict(row) for row in connection.execute(query, parameters).fetchall()]
    finally:
        connection.close()
