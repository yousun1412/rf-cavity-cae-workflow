"""Portable Phase3 R7-water control contract.

This public module intentionally plans and validates only. A real solve needs
user-supplied lawful MPH assets plus a model-specific Java adapter; fixtures
are regression references, never substituted solver output.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any


ALLOWED_POWERS_W = (22200.0, 26080.30128516060, 32000.0)
ALLOWED_SPEEDS_M_S = (0.80, 1.11, 1.50)


class R7WaterError(ValueError):
    pass


@dataclass(frozen=True)
class R7WaterCase:
    case_id: str
    power_w: float
    inlet_velocity_m_s: float
    hot_rf_recalculation: bool
    note: str


def validate_case(raw: dict[str, Any]) -> R7WaterCase:
    required = {"case_id", "power_W", "inlet_velocity_m_s", "hot_rf_recalculation", "note"}
    missing = required - set(raw)
    if missing:
        raise R7WaterError(f"missing fields: {sorted(missing)}")
    power, speed = float(raw["power_W"]), float(raw["inlet_velocity_m_s"])
    if not any(abs(power - value) <= 1e-8 for value in ALLOWED_POWERS_W):
        raise R7WaterError("power_W must be one frozen discrete reference value")
    if not any(abs(speed - value) <= 1e-12 for value in ALLOWED_SPEEDS_M_S):
        raise R7WaterError("inlet_velocity_m_s must be one frozen discrete reference value")
    if raw["hot_rf_recalculation"] is not True:
        raise R7WaterError("hot_rf_recalculation must be true for this verified contract")
    return R7WaterCase(str(raw["case_id"]), power, speed, True, str(raw["note"]))


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def map_speed(mapping_csv: Path, speed: float) -> dict[str, float]:
    matches = [row for row in _rows(mapping_csv) if abs(float(row["Ubulk_m_s"]) - speed) <= 1e-12]
    if len(matches) != 1:
        raise R7WaterError("fixture mapping must have exactly one matching speed")
    row = matches[0]
    return {"Tref_K": float(row["Tref_K"]), "h_body_eq_W_m2K": float(row["h_body_eq_W_m2K"])}


def regression_reference(reference_csv: Path, power: float, speed: float) -> dict[str, float]:
    matches = [row for row in _rows(reference_csv) if abs(float(row["Pfull_W"]) - power) <= 1e-8 and abs(float(row["Ubulk_m_s"]) - speed) <= 1e-12]
    if len(matches) != 1:
        raise R7WaterError("fixture reference must have exactly one matching discrete key")
    row = matches[0]
    return {key: float(row[key]) for key in ("Tmax_K", "max_displacement_m", "hot_frequency_Hz", "delta_f_Hz")}


def source_hashes(*paths: Path) -> dict[str, str]:
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in paths}


def physical_identity(case: R7WaterCase, speed_map: dict[str, float]) -> str:
    value = {"power_W": case.power_w, "inlet_velocity_m_s": case.inlet_velocity_m_s, "hot_rf_recalculation": case.hot_rf_recalculation, **speed_map}
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode("utf-8")).hexdigest()


def plan(cases: list[dict[str, Any]], mapping_csv: Path, reference_csv: Path, accepted: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Return only `REUSE_ACCEPTED`, `RUN_REQUIRED`, or `INVALID`; never solve."""
    accepted = accepted or {}
    seen: set[str] = set(); result: list[dict[str, Any]] = []
    hashes = source_hashes(mapping_csv, reference_csv)
    for raw in cases:
        identifier = str(raw.get("case_id", ""))
        if identifier in seen:
            raise R7WaterError(f"duplicate case_id: {identifier}")
        seen.add(identifier)
        try:
            case = validate_case(raw); mapped = map_speed(mapping_csv, case.inlet_velocity_m_s); reference = regression_reference(reference_csv, case.power_w, case.inlet_velocity_m_s)
            identity = physical_identity(case, mapped)
            old = accepted.get(identity)
            action = "REUSE_ACCEPTED" if old and old.get("source_hashes") == hashes else "RUN_REQUIRED"
            result.append({"case_id": case.case_id, "action": action, "identity": identity, "source_hashes": hashes, **mapped, "reference": reference})
        except (R7WaterError, ValueError) as exc:
            result.append({"case_id": identifier, "action": "INVALID", "error": str(exc)})
    return result
