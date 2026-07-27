from __future__ import annotations

import json
from pathlib import Path

import pytest

from cae_workflow.campaign import CampaignError, build_campaign_plan, write_campaign_plan
from cae_workflow.config import load_config
from cae_workflow.hashing import sha256_json
from cae_workflow.runner import _config_identity, source_hashes
from cae_workflow.state import RunStatus, new_run_state


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(
    not (ROOT / "runs").is_dir(),
    reason="requires optional local accepted-run evidence",
)
CAMPAIGN = ROOT / "campaigns" / "phase38_verified_cases.yaml"
EXPECTED_RUNS = {
    "power_low_20w_h2000": "20260727_161508_m3_power_low_20w_h2000_da613d88",
    "cooling_weak_40w_h1000": "20260727_164004_m3_cooling_weak_40w_h1000_3b778d63",
    "baseline_40w_h2000": "20260727_155647_m3_baseline_40w_h2000_9fd09051",
    "cooling_strong_40w_h4000": "20260727_165103_m3_cooling_strong_40w_h4000_59605996",
    "power_high_80w_h2000": "20260727_162714_m3_power_high_80w_h2000_2aacba30",
}


def _sandbox_campaign(tmp_path: Path, case: str = "case") -> Path:
    configs = tmp_path / "configs"
    configs.mkdir()
    source = (ROOT / "configs" / "m3_baseline_40w_h2000.yaml").read_text(encoding="utf-8")
    source = source.replace("project_root: ../..", f"project_root: {ROOT.parent.as_posix()}")
    source = source.replace("run_root: ../runs", f"run_root: {(tmp_path / 'runs').as_posix()}")
    (configs / "case.yaml").write_text(source, encoding="utf-8")
    campaign = tmp_path / "campaign.yaml"
    campaign.write_text(
        "schema_version: '1.0'\n"
        "campaign_id: sandbox\n"
        "description: sandbox\n"
        "cases:\n"
        f"  - case_id: {case}\n"
        "    config: configs/case.yaml\n",
        encoding="utf-8",
    )
    return campaign


def test_verified_campaign_reuses_all_five_accepted_cases_without_creating_runs() -> None:
    before = {path.name for path in (ROOT / "runs").iterdir()}
    plan = build_campaign_plan(CAMPAIGN)
    assert plan["case_count"] == 5
    assert [case["case_id"] for case in plan["cases"]] == list(EXPECTED_RUNS)
    assert all(case["decision"] == "REUSE_ACCEPTED" for case in plan["cases"])
    assert {case["case_id"]: case["matched_run_id"] for case in plan["cases"]} == EXPECTED_RUNS
    assert {path.name for path in (ROOT / "runs").iterdir()} == before


def test_campaign_hash_and_plan_are_deterministic_except_generated_at() -> None:
    first = build_campaign_plan(CAMPAIGN)
    second = build_campaign_plan(CAMPAIGN)
    assert first["campaign_hash"] == second["campaign_hash"]
    first.pop("generated_at")
    second.pop("generated_at")
    assert first == second


def test_duplicate_case_id_is_rejected(tmp_path: Path) -> None:
    campaign = _sandbox_campaign(tmp_path)
    text = campaign.read_text(encoding="utf-8") + "  - case_id: case\n    config: configs/case.yaml\n"
    campaign.write_text(text, encoding="utf-8")
    with pytest.raises(CampaignError, match="duplicate"):
        build_campaign_plan(campaign, tmp_path)


@pytest.mark.parametrize("config", ["configs/missing.yaml", "../configs/m3_baseline_40w_h2000.yaml", "C:/outside.yaml"])
def test_missing_or_escaping_config_path_is_rejected(tmp_path: Path, config: str) -> None:
    campaign = _sandbox_campaign(tmp_path)
    payload = campaign.read_text(encoding="utf-8").replace("configs/case.yaml", config)
    campaign.write_text(payload, encoding="utf-8")
    with pytest.raises(CampaignError):
        build_campaign_plan(campaign, tmp_path)


def test_existing_output_is_not_overwritten(tmp_path: Path) -> None:
    campaign = _sandbox_campaign(tmp_path)
    output = tmp_path / "campaign_plans" / "plan.json"
    output.parent.mkdir()
    output.write_text('{"preserve": true}\n', encoding="utf-8")
    with pytest.raises(CampaignError, match="already exists"):
        write_campaign_plan(campaign, Path("campaign_plans/plan.json"), tmp_path)
    assert output.read_text(encoding="utf-8") == '{"preserve": true}\n'


def test_config_content_change_changes_config_and_campaign_hash(tmp_path: Path) -> None:
    campaign = _sandbox_campaign(tmp_path)
    first = build_campaign_plan(campaign, tmp_path)
    config = tmp_path / "configs" / "case.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace('name: m3_baseline_40w_h2000', 'name: m3_baseline_40w_h2000_changed'), encoding="utf-8")
    second = build_campaign_plan(campaign, tmp_path)
    assert first["cases"][0]["config_hash"] != second["cases"][0]["config_hash"]
    assert first["campaign_hash"] != second["campaign_hash"]


def test_case_cannot_supply_duplicate_power_or_h_fields(tmp_path: Path) -> None:
    campaign = _sandbox_campaign(tmp_path)
    campaign.write_text(campaign.read_text(encoding="utf-8") + "    P_W: 999\n", encoding="utf-8")
    with pytest.raises(CampaignError, match="only case_id and config"):
        build_campaign_plan(campaign, tmp_path)


def test_failed_run_is_not_reused_as_accepted_evidence(tmp_path: Path) -> None:
    campaign = _sandbox_campaign(tmp_path)
    config = load_config(tmp_path / "configs" / "case.yaml")
    state = new_run_state("failed", config.name, sha256_json(_config_identity(config)), source_hashes(config), config.workflow_mode)
    state.status = RunStatus.FAILED_PHYSICS_GATE
    state.save(tmp_path / "runs" / "failed" / "state.json")
    plan = build_campaign_plan(campaign, tmp_path)
    assert plan["cases"][0]["decision"] == "NO_ACCEPTED_MATCH"
    assert plan["cases"][0]["matched_run_id"] is None


def test_write_plan_contains_config_sourced_power_and_h(tmp_path: Path) -> None:
    campaign = _sandbox_campaign(tmp_path)
    plan = write_campaign_plan(campaign, Path("campaign_plans/plan.json"), tmp_path)
    output = json.loads((tmp_path / "campaign_plans" / "plan.json").read_text(encoding="utf-8"))
    assert output == plan
    assert plan["cases"][0]["P_W"] == 40.0
    assert plan["cases"][0]["h_W_m2K"] == 2000.0
