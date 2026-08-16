# RF Cavity Multiphysics Automation Workflow

A reproducible local workflow built around an existing COMSOL RF-cavity model. It automates parameterized operating conditions, partitioned RF–thermal–structural iteration, physics and regression gates, report generation, evidence indexing, and a local Streamlit GUI.

This repository demonstrates multiphysics simulation engineering and COMSOL workflow automation. It is not a universal CAE platform, a real cooling-loop model, experimental validation, or engineering sign-off.

## Repository layout

```text
cae_workflow/   Python package, CLI, GUI, tests, templates, and documentation
tools/          Selected COMSOL Java adapter source
handoff/        Frozen technical-state note
models/         User-supplied local MPH assets; intentionally not distributed
results/        User-supplied reference data; intentionally not distributed
```

## Quick verification without COMSOL

```powershell
cd .\cae_workflow
python -m pip install -e ".[gui,test]"
python -m pytest -q
python -m compileall -q .\src .\gui .\tests .\cae.py
python -m streamlit run .\gui\app.py --server.address 127.0.0.1
```

These commands verify the public Python package and GUI shell. Reproducing a numerical solve additionally requires a licensed COMSOL installation, the required RF capability, local MPH models, and reference CSV files.

## Documentation

- [Workflow README](cae_workflow/README.md)
- [User manual](cae_workflow/用户手册.md)
- [Architecture](cae_workflow/docs/ARCHITECTURE.md)
- [Reproduction guide](cae_workflow/docs/REPRODUCTION.md)
- [Open-source boundary](cae_workflow/docs/OPEN_SOURCE_BOUNDARY.md)
- [Project closeout](cae_workflow/docs/PROJECT_CLOSEOUT.md)
- [R7 water adapter boundary](cae_workflow/docs/R7_WATER_ADAPTER.md)
- [Reusable-workflow extension guide](cae_workflow/docs/ADDING_A_WORKFLOW.md)

## Result language

- `ACCEPTED`: physics gates and an available internal historical regression both pass.
- `PHYSICS_VALID_NO_REFERENCE`: the calculation and physics gates pass, but no internal regression reference is available.

The latter must not be described as internally benchmarked or experimentally validated.

## License status

No open-source license has been selected. The repository is public for portfolio review and reproducibility inspection; reuse, redistribution, or derivative publication requires separate permission until a license is added.
