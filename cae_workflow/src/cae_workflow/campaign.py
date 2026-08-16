from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path, PurePath
from typing import Any

import yaml

from .config import WorkflowConfig, load_config
from .hashing import sha256_json
from .run_query import find_accepted_duplicate
from .runner import _config_identity, source_hashes


class CampaignError(ValueError):
    pass


def _workflow_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _relative_config_path(raw: object, workflow_root: Path) -> tuple[str, Path]:
    if not isinstance(raw, str) or not raw:
        raise CampaignError("campaign case config must be a nonempty relative path")
    candidate = PurePath(raw)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise CampaignError(f"campaign config path escapes the allowed directory: {raw}")
    resolved = (workflow_root / candidate).resolve()
    allowed = (workflow_root / "configs").resolve()
    if not resolved.is_relative_to(allowed) or resolved.suffix.lower() not in {".yaml", ".yml"}:
        raise CampaignError(f"campaign config path is outside configs/: {raw}")
    if not resolved.is_file():
        raise CampaignError(f"campaign config does not exist: {raw}")
    return candidate.as_posix(), resolved


def _load_campaign(campaign_path: Path) -> dict[str, Any]:
    if not campaign_path.is_file():
        raise CampaignError(f"campaign file does not exist: {campaign_path}")
    with campaign_path.open("r", encoding="utf-8") as handle:
        payload = yaml.safe_load(handle)
    if not isinstance(payload, dict):
        raise CampaignError("campaign must be a mapping")
    for field in ("schema_version", "campaign_id", "description", "cases"):
        if field not in payload:
            raise CampaignError(f"campaign missing required field: {field}")
    if not isinstance(payload["campaign_id"], str) or not payload["campaign_id"]:
        raise CampaignError("campaign_id must be a nonempty string")
    if not isinstance(payload["description"], str):
        raise CampaignError("campaign description must be a string")
    if not isinstance(payload["cases"], list) or not payload["cases"]:
        raise CampaignError("campaign cases must be a nonempty list")
    return payload


def _case_record(
    case: object,
    workflow_root: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(case, dict):
        raise CampaignError("campaign case must be a mapping")
    if set(case) != {"case_id", "config"}:
        raise CampaignError("campaign case must contain only case_id and config")
    case_id = case["case_id"]
    if not isinstance(case_id, str) or not case_id:
        raise CampaignError("campaign case_id must be a nonempty string")
    config_display, config_path = _relative_config_path(case["config"], workflow_root)
    config: WorkflowConfig = load_config(config_path)
    config_hash = sha256_json(_config_identity(config))
    frozen = source_hashes(config)
    matched = find_accepted_duplicate(config.resolve_paths().run_root, config_hash, frozen, _config_identity(config))
    record = {
        "case_id": case_id,
        "config_path": config_display,
        "config_hash": config_hash,
        "P_W": config.total_power_w,
        "h_W_m2K": config.hconv_w_m2k,
        "frozen_source_hashes": frozen,
        "decision": "REUSE_ACCEPTED" if matched else "NO_ACCEPTED_MATCH",
        "matched_run_id": matched.state.run_id if matched else None,
        "matched_run_status": str(matched.state.status) if matched else None,
    }
    identity = {
        "case_id": case_id,
        "config_path": config_display,
        "config_hash": config_hash,
        "frozen_source_hashes": frozen,
    }
    return record, identity


def build_campaign_plan(campaign_path: Path, workflow_root: Path | None = None) -> dict[str, Any]:
    root = (workflow_root or _workflow_root()).resolve()
    campaign = _load_campaign(campaign_path.resolve())
    records: list[dict[str, Any]] = []
    identities: list[dict[str, Any]] = []
    seen: set[str] = set()
    for case in campaign["cases"]:
        record, identity = _case_record(case, root)
        if record["case_id"] in seen:
            raise CampaignError(f"duplicate campaign case_id: {record['case_id']}")
        seen.add(record["case_id"])
        records.append(record)
        identities.append(identity)
    campaign_hash = sha256_json(
        {
            "schema_version": campaign["schema_version"],
            "campaign_id": campaign["campaign_id"],
            "description": campaign["description"],
            "cases": identities,
        }
    )
    return {
        "schema_version": campaign["schema_version"],
        "campaign_id": campaign["campaign_id"],
        "campaign_hash": campaign_hash,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project_root": str(root),
        "case_count": len(records),
        "cases": records,
    }


def write_campaign_plan(
    campaign_path: Path,
    output_path: Path,
    workflow_root: Path | None = None,
) -> dict[str, Any]:
    root = (workflow_root or _workflow_root()).resolve()
    if output_path.is_absolute() or ".." in output_path.parts:
        raise CampaignError("campaign plan output must be a relative path within the workflow root")
    output = (root / output_path).resolve()
    if not output.is_relative_to(root):
        raise CampaignError("campaign plan output escapes the workflow root")
    if output.exists():
        raise CampaignError(f"campaign plan output already exists: {output}")
    plan = build_campaign_plan(campaign_path, root)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="") as handle:
        json.dump(plan, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return plan
