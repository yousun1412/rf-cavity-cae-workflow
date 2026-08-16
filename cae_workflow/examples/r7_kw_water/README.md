# Public R7 kW-water fixture

These small, de-identified scalar fixtures exercise the fixed discrete input contract and read-only campaign planning. They are regression references only: they cannot perform a COMSOL solve and must never be substituted for newly calculated results. A real run requires licensed COMSOL, lawful user-supplied MPH models, a model-specific Java adapter, and independently verified gates.

```powershell
python -c "from pathlib import Path; import yaml; from cae_workflow.r7_water import plan; p=Path('examples/r7_kw_water'); print(plan(yaml.safe_load((p/'r7_kw_water_fixture.yaml').read_text())['cases'],p/'r5a_fixture.csv',p/'r5c_fixture.csv'))"
```
