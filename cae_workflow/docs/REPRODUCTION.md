# Reproduction

## Prerequisites

Install Python dependencies and, for a new calculation, your own licensed COMSOL installation with the required RF capability. Real MPH models and local run evidence are intentionally excluded from the Git package.

```powershell
python -m pip install -e ".[gui]"
python .\cae.py doctor --project-config .\configs\baseline_40w.yaml --json
```

`doctor` confirms only executable discovery and version. It does not check a license or solve a model.

## Code-level reproduction from the public snapshot

The public snapshot is intentionally usable without COMSOL, MPH, formal runs, or raw result CSVs:

```powershell
python -m pip install -e ".[gui,test]"
python -m pytest -q
python -m compileall -q .\src .\gui .\tests .\cae.py
python -m streamlit run .\gui\app.py --server.address 127.0.0.1
```

These commands check package behavior and the local GUI shell only. They do not reproduce a numerical solve.

## Verified baseline reproduction

Use the local `configs/m3_baseline_40w_h2000.yaml` together with the required local frozen models, reference CSVs and Java sources. First inspect its identity and references:

```powershell
python .\cae.py validate .\configs\m3_baseline_40w_h2000.yaml
python .\cae.py check-reference .\configs\baseline_40w.yaml
```

Run only when no identical completed evidence exists. The workflow creates a new independent run directory and records all inputs, logs, checks and reports. Never edit historical run evidence to make it pass.

Without the required local MPH and reference CSV assets, these `validate` and `check-reference` commands return `INVALID` by design. A parseable public YAML is an interface template, not a self-contained COMSOL case.

## New single condition

Create a copy of a supported parameterized configuration, set P and h within its declared bounds, then submit it through the local GUI or CLI. Before solving, verify COMSOL discovery, the requested values, the configuration identity and the duplicate result. A new condition without an internal regression reference may finish as `PHYSICS_VALID_NO_REFERENCE`; that is not `ACCEPTED`.

## Result checks

Use `status`, `report` and `locate` with the run ID. Inspect mapped power, thermal balance, smoke-test, Qsh/mode and convergence gates. The report differentiates physical checks from internal historical regression checks.

## Without COMSOL

You can run Python tests, inspect existing runs, generate reports, locate evidence, plan campaigns and rebuild the SQLite index. You cannot reproduce electromagnetic, thermal or structural solves without a local licensed installation and the excluded model assets.

## Files not distributed

Real MPH models, generated run folders, solver logs, raw CSV outputs, local COMSOL preferences, licenses, executable paths and SQLite indexes remain local. See [OPEN_SOURCE_BOUNDARY](OPEN_SOURCE_BOUNDARY.md).
# Public R7-water fixture smoke

The fixture has no COMSOL dependency:

```powershell
python -m pytest -q tests/test_r7_water_public.py
python -c "from pathlib import Path; import yaml; from cae_workflow.r7_water import plan; p=Path('examples/r7_kw_water'); print(plan(yaml.safe_load((p/'r7_kw_water_fixture.yaml').read_text())['cases'],p/'r5a_fixture.csv',p/'r5c_fixture.csv'))"
```

It only validates orchestration contracts. A real solve requires user-supplied licensed COMSOL, lawful models and model-specific Java operations.
