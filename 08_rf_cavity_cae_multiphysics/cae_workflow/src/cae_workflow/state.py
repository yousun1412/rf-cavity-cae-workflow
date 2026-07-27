from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class RunStatus(StrEnum):
    CREATED = "CREATED"
    PREFLIGHT = "PREFLIGHT"
    RUNNING = "RUNNING"
    VALIDATING = "VALIDATING"
    ACCEPTED = "ACCEPTED"
    PHYSICS_VALID_NO_REFERENCE = "PHYSICS_VALID_NO_REFERENCE"
    PHYSICS_VALID_BUT_REGRESSION_DRIFT = "PHYSICS_VALID_BUT_REGRESSION_DRIFT"
    FAILED_PHYSICS_GATE = "FAILED_PHYSICS_GATE"
    FAILED_EXECUTION = "FAILED_EXECUTION"
    NON_VALIDATED = "NON_VALIDATED"


class RunState(BaseModel):
    schema_version: str = "1.0"
    run_id: str
    name: str
    status: RunStatus
    created_at: str
    updated_at: str
    config_hash: str
    source_hashes: dict[str, str]
    workflow_mode: str = "m1_legacy"
    parameterization: dict[str, str | float] = Field(default_factory=dict)
    stages: dict[str, str] = Field(default_factory=dict)
    error: str | None = None
    metrics: dict[str, int | float | str] = Field(default_factory=dict)

    def save(self, path: Path) -> None:
        self.updated_at = utc_now()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temp_path.replace(path)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_state(path: Path) -> RunState:
    return RunState.model_validate_json(path.read_text(encoding="utf-8"))


def new_run_state(
    run_id: str,
    name: str,
    config_hash: str,
    source_hashes: dict[str, str],
    workflow_mode: str = "m1_legacy",
    parameterization: dict[str, str | float] | None = None,
) -> RunState:
    now = utc_now()
    return RunState(
        run_id=run_id,
        name=name,
        status=RunStatus.CREATED,
        created_at=now,
        updated_at=now,
        config_hash=config_hash,
        source_hashes=source_hashes,
        workflow_mode=workflow_mode,
        parameterization=parameterization or {},
    )
