# Architecture

## Flow

```text
Streamlit GUI / CLI
        ↓
Python workflow services
  ├─ configuration parsing and bounds
  ├─ configuration + frozen-source identities
  ├─ duplicate protection and GUI job lock
  └─ report generation
        ↓
COMSOL adapter
  ├─ executable discovery / bounded version check
  └─ isolated batch workspace
        ↓
RF → thermal → structural outer loop
        ↓
validation gates → state.json / validation.json / reports
        ↓
optional SQLite evidence index
```

## Evidence model

Each calculation owns an independent `runs/<run_id>/` directory. `state.json`, `validation.json`, generated source, result CSVs, logs and Markdown/HTML reports are the evidence for that run. Runs are never overwritten.

JSON carries run state and validation details. Hashes identify the parsed configuration, frozen source files, and, for parameterized work, the template. Exact completed identities are protected against accidental duplicate execution.

SQLite is a derived, rebuildable read-only index of formal run evidence. It is not a source of truth and is not required by CLI, GUI, report, locate or campaign planning.

## GUI control boundary

The GUI calls Python service modules directly; it does not shell out to `cae.py` for reads. A GUI submission creates a job record under `gui_jobs/` and starts an isolated worker process. The worker rechecks configuration, frozen-source and COMSOL identities before execution. An atomic active-job lock limits GUI submission to one active job. The job record is operational metadata; final calculation status remains `runs/<run_id>/state.json`.

No GUI path deletes, overwrites, moves or force-reruns historical evidence.
# Extension note: R7-water control contract

The optional `cae_workflow.r7_water` module is a fixture-backed example of the same control-layer pattern: fixed YAML case → speed mapping → discrete regression reference → read-only `REUSE_ACCEPTED`/`RUN_REQUIRED` plan. It has no public MPH or solver implementation; a real COMSOL workflow requires a separate, verified adapter.
