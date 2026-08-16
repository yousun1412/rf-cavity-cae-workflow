from __future__ import annotations

from pathlib import Path
from typing import Any


_PORTABLE_PATH_FIELDS = {
    "java", "cold_rf_model", "thermal_structural_model", "reference_iteration_csv",
    "reference_mapping_csv", "reference_qsh_csv", "parameterized_template",
}


def portable_config_identity(config: Any) -> dict[str, Any]:
    """Return a physical-workflow identity independent of host path spelling."""
    if hasattr(config, "model_dump"):
        payload = config.model_dump(mode="json", exclude={"config_path"})
    else:
        payload = dict(config)
    payload.pop("project_root", None); payload.pop("run_root", None)
    execution = dict(payload.get("execution", {})); execution.pop("comsol_bin", None); payload["execution"] = execution
    source = dict(payload.get("source", {}))
    for field in _PORTABLE_PATH_FIELDS:
        if source.get(field) is not None:
            source[field] = str(source[field]).replace("\\", "/")
    payload["source"] = source
    return payload


def identity_from_resolved_config(run_dir: Path) -> dict[str, Any] | None:
    """Read a historical snapshot without modifying its evidence."""
    import json

    path = run_dir / "resolved_config.json"
    if not path.is_file():
        return None
    try:
        return portable_config_identity(json.loads(path.read_text(encoding="utf-8"))["config"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
