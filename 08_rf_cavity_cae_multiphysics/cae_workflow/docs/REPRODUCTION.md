# Reproduction

## Prerequisites

Install Python dependencies and, for a new calculation, your own licensed COMSOL installation with the required RF capability. Real MPH models and local run evidence are intentionally excluded from the Git package.

```powershell
python -m pip install -e ".[gui]"
python .\cae.py doctor --project-config .\configs\baseline_40w.yaml --json
```

`doctor` confirms only executable discovery and version. It does not check a license or solve a model.

## Verified baseline reproduction

Use the local `configs/m3_baseline_40w_h2000.yaml` together with the required local frozen models and Java sources. First inspect its identity and references:

```powershell
python .\cae.py validate .\configs\m3_baseline_40w_h2000.yaml
python .\cae.py check-reference .\configs\baseline_40w.yaml
```

Run only when no identical completed evidence exists. The workflow creates a new independent run directory and records all inputs, logs, checks and reports. Never edit historical run evidence to make it pass.

## New single condition

Create a copy of a supported parameterized configuration, set P and h within its declared bounds, then submit it through the local GUI or CLI. Before solving, verify COMSOL discovery, the requested values, the configuration identity and the duplicate result. A new condition without an internal regression reference may finish as `PHYSICS_VALID_NO_REFERENCE`; that is not `ACCEPTED`.

## Result checks

Use `status`, `report` and `locate` with the run ID. Inspect mapped power, thermal balance, smoke-test, Qsh/mode and convergence gates. The report differentiates physical checks from internal historical regression checks.

## Without COMSOL

You can run Python tests, inspect existing runs, generate reports, locate evidence, plan campaigns and rebuild the SQLite index. You cannot reproduce electromagnetic, thermal or structural solves without a local licensed installation and the excluded model assets.

## Files not distributed

Real MPH models, generated run folders, solver logs, raw CSV outputs, local COMSOL preferences, licenses, executable paths and SQLite indexes remain local. See [OPEN_SOURCE_BOUNDARY](OPEN_SOURCE_BOUNDARY.md).
