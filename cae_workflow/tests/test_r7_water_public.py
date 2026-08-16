from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from cae_workflow.r7_water import R7WaterError, plan, validate_case


FIXTURE = Path(__file__).resolve().parents[1] / "examples" / "r7_kw_water"


def test_fixture_plan_has_fixed_cases_and_no_solver() -> None:
    cases = yaml.safe_load((FIXTURE / "r7_kw_water_fixture.yaml").read_text(encoding="utf-8"))["cases"]
    records = plan(cases, FIXTURE / "r5a_fixture.csv", FIXTURE / "r5c_fixture.csv")
    assert [record["action"] for record in records] == ["RUN_REQUIRED", "RUN_REQUIRED"]
    assert all("reference" in record for record in records)


def test_non_grid_input_is_invalid_and_duplicate_identifier_is_rejected() -> None:
    with pytest.raises(R7WaterError):
        validate_case({"case_id": "bad", "power_W": 25000, "inlet_velocity_m_s": 1.11, "hot_rf_recalculation": True, "note": "x"})
    cases = [{"case_id": "x", "power_W": 22200, "inlet_velocity_m_s": 0.8, "hot_rf_recalculation": True, "note": "x"}] * 2
    with pytest.raises(R7WaterError, match="duplicate"):
        plan(cases, FIXTURE / "r5a_fixture.csv", FIXTURE / "r5c_fixture.csv")


def test_reuse_requires_same_identity_and_all_fixture_hashes() -> None:
    raw = {"case_id": "x", "power_W": 26080.30128516060, "inlet_velocity_m_s": 1.11, "hot_rf_recalculation": True, "note": "x"}
    first = plan([raw], FIXTURE / "r5a_fixture.csv", FIXTURE / "r5c_fixture.csv")[0]
    accepted = {first["identity"]: {"source_hashes": first["source_hashes"]}}
    assert plan([raw], FIXTURE / "r5a_fixture.csv", FIXTURE / "r5c_fixture.csv", accepted)[0]["action"] == "REUSE_ACCEPTED"
    accepted[first["identity"]]["source_hashes"] = {"different": "hash"}
    assert plan([raw], FIXTURE / "r5a_fixture.csv", FIXTURE / "r5c_fixture.csv", accepted)[0]["action"] == "RUN_REQUIRED"
