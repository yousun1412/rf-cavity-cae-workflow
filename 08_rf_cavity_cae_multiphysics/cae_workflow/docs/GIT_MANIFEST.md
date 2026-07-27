# Git manifest

## Included categories

- `cae_workflow/src/`, `gui/`, `tests/`, `templates/` and explicitly selected Java source needed to understand the adapter.
- Safe YAML configuration templates, CLI launcher and dependency metadata.
- README, user manual, architecture, reproduction, closeout and open-source-boundary documents.
- Sanitized examples and verified non-empty GUI screenshots.
- Public YAML configuration templates with relative placeholder COMSOL paths; they parse but require user-provided MPH and reference assets before a solve.
- Lightweight temporary test fixtures. Default public tests do not require local `runs/`, registry, GUI jobs, MPH or raw result CSVs.

## Excluded categories

| Category | Reason | Local preservation location |
| --- | --- | --- |
| COMSOL MPH models | Large, proprietary/runtime-dependent model assets | `08_rf_cavity_cae_multiphysics/models/` |
| Formal and diagnostic runs, raw CSV, solver logs | Immutable local calculation evidence; may contain machine paths | `cae_workflow/runs/`, `cae_workflow/configs/runs/` |
| GUI job metadata and generated GUI configs | Local operational state | `cae_workflow/gui_jobs/`, `cae_workflow/configs/gui_cases/` |
| SQLite registry | Rebuildable derived cache | `cae_workflow/registry/` |
| COMSOL preferences, recovery, classes and caches | Machine/runtime generated files | ignored by repository rules |

## Publication checks

Before publication, review staged content for absolute paths, usernames, PID values, license details, tokens, copyright-restricted material, models, logs and files larger than 50 MB. The package includes no COMSOL license or model. Remote publication, selection of an open-source license and confirmation of third-party redistribution rights require the user's separate decision.
