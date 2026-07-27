from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from cae_workflow.config import Quantity, load_config


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs" / "baseline_40w.yaml"


def test_quantity_requires_explicit_unit() -> None:
    with pytest.raises(ValueError, match="带单位字符串"):
        Quantity.parse(40, {"W"})  # type: ignore[arg-type]


def test_quantity_rejects_wrong_dimension_unit() -> None:
    with pytest.raises(ValueError, match="不受支持"):
        Quantity.parse("40[K]", {"W"})


def test_baseline_config_resolves_existing_reference_inputs() -> None:
    if not (ROOT.parent / "models").is_dir():
        pytest.skip("requires optional local model assets")
    config = load_config(CONFIG)
    paths = config.resolve_paths()
    assert config.parameters.total_power_quantity.value == 40
    assert config.parameters.convection_quantity.value == 2000
    assert paths.java.exists()
    assert paths.cold_rf_model.exists()
    assert paths.reference_iteration_csv.exists()
    assert paths.run_root == ROOT / "runs"


def test_m1_rejects_nonbaseline_power(tmp_path: Path) -> None:
    text = CONFIG.read_text(encoding="utf-8").replace('total_power: "40[W]"', 'total_power: "80[W]"')
    path = tmp_path / "invalid.yaml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ValidationError, match="只支持固定40 W"):
        load_config(path)
