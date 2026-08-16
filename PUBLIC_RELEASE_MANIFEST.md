# Public release manifest: R7 water workflow closeout

## Exact files to stage

- `README.md`
- `cae_workflow/docs/ARCHITECTURE.md`
- `cae_workflow/docs/REPRODUCTION.md`
- `cae_workflow/docs/ADDING_A_WORKFLOW.md`
- `cae_workflow/docs/R7_WATER_ADAPTER.md`
- `cae_workflow/gui/jobs.py`
- `cae_workflow/src/cae_workflow/identity.py`
- `cae_workflow/src/cae_workflow/runner.py`
- `cae_workflow/src/cae_workflow/run_query.py`
- `cae_workflow/src/cae_workflow/campaign.py`
- `cae_workflow/src/cae_workflow/r7_water.py`
- `cae_workflow/tests/test_run_query.py`
- `cae_workflow/tests/test_r7_water_public.py`
- `cae_workflow/examples/r7_kw_water/README.md`
- `cae_workflow/examples/r7_kw_water/r7_kw_water_fixture.yaml`
- `cae_workflow/examples/r7_kw_water/r5a_fixture.csv`
- `cae_workflow/examples/r7_kw_water/r5c_fixture.csv`
- `PUBLIC_RELEASE_MANIFEST.md`

## Explicit exclusions

No `.mph`, COMSOL preference, class/build artifact, run directory, solver log, proprietary documentation, personal absolute path, credential, token, or large binary is included. Public fixtures are de-identified scalar test data and cannot replace a real solver result.

## License decision

No `LICENSE` currently exists in this repository. This release must not be presented as granting open-source reuse rights until the repository owner selects a license.
