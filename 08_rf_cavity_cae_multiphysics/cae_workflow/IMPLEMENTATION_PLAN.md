# Phase38 automation implementation plan

## M1 — baseline one-click reproduction: completed and accepted

The isolated 40 W baseline uses frozen Phase38 Java, MPH, CSV, and report evidence. The accepted run `20260727_110043_baseline_40w_e8f4156a` converged at iteration 3 with maximum temperature rise 0.292391 K, maximum displacement 0.447008 um, and detuning -8.414822 kHz. Physical gates, historical regression gates, and the no-COMSOL test suite passed.

## M2-R1 — run query, duplicate protection, and diagnostic reports: completed

- `list` lists only formal `runs/` records by default, with an explicit `--diagnostic` view for `configs/runs/` diagnostics.
- `status` and `report` resolve either complete run directories or run IDs.
- Exact duplicates are detected before a new run is created by comparing configuration and all three frozen-source SHA-256 hashes against formal `ACCEPTED` records. `--force` is required to create an exact duplicate; existing run directories are never overwritten.
- Markdown and standalone HTML reports cover accepted, execution-failed, physics-gate-failed, and regression-drift statuses. Failure reports identify the failed stage, error summary, stage states, and unavailable metrics.
- The accepted baseline and the first file-permission diagnostic record have regenerated Markdown and HTML reports.
- No-COMSOL tests cover run-ID resolution, formal-list isolation, complete duplicate matching, failure reports, and HTML escaping.

## M3-R1A — P/h parameterization audit: completed

The audit established the physical P injection (`pw = P * fraction / area`) and the model-backed h injection (`comp1/ht/conv`, property `h=hconv`, baseline `2000[W/(m^2*K)]`). A read-only COMSOL API program recorded the feature type, properties, and selection without solve, mesh, or save. The resulting contract is `configs/m3_parameter_contract.json`; no parameter injection or scan implementation is included in this milestone.

## Explicitly out of scope

- New COMSOL calculations or parameter conditions.
- At M3-R1A, parameter scans, power or convection changes, resume/cancel, databases, web APIs, GUIs, parallel execution, or optimization.
- Changes to frozen Phase38 source, models, results, or reports.

## M3-R1B — parameterized 40 W / h=2000 baseline: completed

The independently rendered parameterized Java template was accepted in formal run `20260727_155647_m3_baseline_40w_h2000_9fd09051`. Its three iterations converged with maximum temperature rise 0.292391417 K, maximum displacement 0.447008439 um, and detuning -8.414822233 kHz; physical, historical-regression, and per-iteration parameter-audit gates all passed.

Two earlier M3 attempts remain `FAILED_PHYSICS_GATE` diagnostic evidence: the first had an unescaped comma-delimited selection field, and the second had a missing `pre_solve` CSV field. The accepted audit uses a pipe-delimited 28-boundary selection and validates every `pre_solve` and `iteration` record. The conclusion is limited to reproducing the Phase38 result at the verified 40 W, `h=2000 W/(m^2*K)` baseline; no planned P/h range has been validated.

## M3-R2 — 20 W / h=2000 sentinel case: completed

Formal run `20260727_161508_m3_power_low_20w_h2000_da613d88` was accepted at 20 W and `h=2000 W/(m^2*K)`. It converged at iteration 3 with maximum temperature rise 0.146195750 K, maximum displacement 0.223504325 um, and detuning -4.204976672 kHz. Its 20 W-specific regression gates, 26-segment mapped-power closure, per-iteration parameter audit, thermal balance, and mode-tracking gates passed.

The 20 W values agree with the frozen Phase38 20 W sensitivity references within the specified tolerances. Relative to the accepted 40 W baseline, the temperature, displacement, and absolute-detuning ratios are 0.50000014, 0.50000024, and 0.49971070 respectively. This is only a model-internal near-linear-trend cross-check for the two controlled cases; it does not validate the planned 20–80 W range or a real operating range.

## M3-R3 — 80 W / h=2000 sentinel case: completed

Formal run `20260727_162714_m3_power_high_80w_h2000_2aacba30` was accepted at 80 W and `h=2000 W/(m^2*K)`. It converged at iteration 4 with maximum temperature rise 0.585689065 K, maximum displacement 0.893364623 um, and detuning -16.814483106 kHz. Its 80 W-specific regression gates, 26-segment mapped-power closure, per-iteration parameter audit, thermal balance, and mode-tracking gates passed.

The 80 W values agree with the frozen Phase38 80 W sensitivity references within specified tolerances. Relative to the accepted 40 W baseline, the temperature, displacement, and absolute-detuning ratios are 2.00309937, 1.99854084, and 1.99819826 respectively. The parameterized chain has been verified only at the discrete 20/40/80 W cases with `h=2000 W/(m^2*K)`; the model response shows a near-linear trend. It does not validate a continuous 20–80 W operating range or a real device power range.

## M3-R4 — 40 W / h=1000 weak-cooling sentinel case: completed

Formal run `20260727_164004_m3_cooling_weak_40w_h1000_3b778d63` was accepted at 40 W and `h=1000 W/(m^2*K)`. It converged at iteration 3 with maximum temperature rise 0.547507516 K, maximum displacement 0.859112720 um, and detuning -15.742269454 kHz. The requested/effective hconv audit, active `comp1/ht/conv` type/property/selection audit, 26-segment mapped-power closure, thermal balance, mode tracking, and h=1000-specific regression gates all passed.

The values agree with the frozen h=1000 Phase38 sensitivity references within specified tolerances. Relative to the accepted 40 W, h=2000 baseline, the temperature, displacement, and absolute-detuning ratios are 1.87251569, 1.92191611, and 1.87077861 respectively. At 40 W, the automation chain has been verified for two discrete equivalent-convection conditions, h=1000 and h=2000 W/(m^2*K); weaker equivalent cooling increases temperature rise, deformation, and detuning magnitude. This is not a real water-cooling system, CFD validation, or continuous convection-range sign-off.

## M3-R5 — 40 W / h=4000 strong-cooling sentinel case: completed

Formal run `20260727_165103_m3_cooling_strong_40w_h4000_59605996` was accepted at 40 W and `h=4000 W/(m^2*K)`. It converged at iteration 3 with maximum temperature rise 0.156618104 K, maximum displacement 0.227470522 um, and detuning -4.423724994 kHz. The requested/effective hconv audit, active `comp1/ht/conv` type/property/selection audit, 26-segment mapped-power closure, thermal balance, mode tracking, and h=4000-specific regression gates all passed.

The values agree with the frozen h=4000 Phase38 sensitivity references within specified tolerances. Relative to the accepted 40 W, h=2000 baseline, the temperature, displacement, and absolute-detuning ratios are 0.53564535, 0.50887299, and 0.52570629 respectively. The discrete h=1000/2000/4000 results are monotonic: stronger equivalent cooling reduces temperature rise, deformation, and detuning magnitude. This is not a real water-cooling design, CFD validation, or continuous h-range sign-off.

## M4-R1 — multi-case Campaign manifest and read-only planner: completed

The `campaign plan` command reads a manifest and its referenced configuration files, calculates full configuration and frozen-source identities, and checks formal `runs/` for exact `ACCEPTED` matches. It wrote `campaign_plans/phase38_verified_cases.json` for the five accepted M3 cases, each with a `REUSE_ACCEPTED` decision and its matched run ID. The planner rejects duplicate case IDs, missing or escaping configuration paths, and an existing output path; it never creates a run directory or invokes COMSOL.

This milestone implements read-only planning, hash tracking, and accepted-result reuse identification for multiple configurations. It does not implement campaign execution, batch solving, scheduling, queues, databases, cancellation/resume, or a task-dispatch platform.

## M4-R2 — SQLite run-evidence index and read-only query: completed

`registry build` produced `registry/cae_runs.sqlite` from the eight formal run directories: six `ACCEPTED` and two `FAILED_PHYSICS_GATE`. The database records run identity, source hashes, parameterization, metrics, validation state, report paths, and ordered physics/regression gates. It passed `PRAGMA integrity_check` and `PRAGMA foreign_key_check`.

Formal run directories remain the immutable evidence source; the SQLite database is a derived index that can be reconstructed from run evidence and never writes back to it. `registry stats` and `registry list` open the database read-only, with predefined parameterized status/workflow filters. This milestone does not implement a task scheduling database, campaign execution, batch solve, GUI, API, queue, cancellation/resume, or simulation-platform backend.

## M4-R2A — portable SQLite relative-path contract reserve: completed

Registry schema 1.1 adds relative POSIX path fields for state, validation, resolved configuration, workspace, generated Java, results, parameter audit, logs, and reports. Each non-null path is rooted at `cae_workflow`, points to existing formal-run evidence, and contains neither a drive path nor user-specific absolute context. Metadata now records `source_root="runs"` rather than a local absolute path.

At M4-R2A, these fields were a portable locating-contract reserve only: no `locate` command or file-opening UI had yet been added. M4-R3R2 subsequently added the SQLite-independent read-only locator. No COMSOL discovery, GUI, or SQLite dependency was added to single-run execution, `status`, `report`, or Campaign planning. The database remains a rebuildable derived index, not a fact source.

## M4-R3R1 — COMSOL environment discovery and run-entry compatibility: completed

The independent `environment.py` module and `cae.py doctor` command discover Windows COMSOL executables in fixed priority order: CLI, `CAE_COMSOL_BIN`, `COMSOL_BIN`, read-only user TOML, PATH, registry, default directories, then the legacy project-config path. Validation requires consistent `comsolbatch.exe`, `comsolcompile.exe`, and `comsol.exe` in one installation tree. Version probing uses `comsolbatch.exe -version` with a bounded timeout and process-tree cleanup; no model, Java compile, or license check is performed.

On the original verification machine, both project-config and explicit CLI discovery resolved a local COMSOL bin directory and parsed version `6.4.0.293`. The optional `run --comsol-bin` value is an invocation-only executable override; it does not alter configuration files, configuration hashes, frozen evidence, or existing formal runs. This is Windows environment discovery only, not cross-platform solve validation, license validation, or proof of model-solve capability.

## M4-R3R2 — single-run evidence locator: completed

`cae.py locate <run_id>` and `--json` now directly enumerate classified paths from the selected formal or diagnostic run root: state, validation, resolved configuration, workspace, generated Java, fixed CSV result files, M3 parameter audit, batch log, and Markdown/HTML reports. Every entry provides a portable relative path, current-machine absolute path, and existence flag. Root containment and path-escape checks are enforced.

The locator is independent of SQLite and makes no writes: it does not open, copy, regenerate, validate, or solve any artifact. Missing outputs are reported only as `exists=false`; locating files is not validation of a result or a simulation outcome.

## M5-R1 — local read-only Streamlit GUI console: completed

The optional local Streamlit interface reads formal `runs/` evidence directly, without requiring SQLite. It provides a project overview, an on-demand COMSOL executable/version discovery button, run-history status filtering, run details with separate physical and regression gates, file-location display, and a safe text-only preview/download of existing HTML reports. Diagnostic runs remain isolated, absent values are shown as unavailable rather than zero, and failed runs remain visibly failed.

The GUI has no simulation, run-creation, mutation, deletion, file-opening, registry-write, license-check, model-solve, queue, or multi-user capability. It is a local read-only visualization console for the RF-thermal-structural automation workflow, not industrial monitoring or an engineering sign-off interface.

## M5-R2 — GUI controlled single-run submission and background status: completed

The local GUI can now submit one existing `configs/` YAML through a separate Python worker after explicit confirmation, a valid COMSOL discovery result, and exact-identity duplicate screening. The GUI neither edits configuration values nor reimplements the solve, validation, or reporting chain: the worker calls the existing configuration loader, discovery, duplicate protection, execution, and report generation functions. `gui_jobs/` records submission and worker state only; each final physical result remains governed by the created run's `state.json` and validation gates.

Only one GUI job may be active. Exact accepted duplicates are blocked without a force control, and the GUI provides no batch, parallel, cancel, pause, resume, deletion, or overwrite capability. The background status view survives browser refresh because it reads job records, but a submitted or worker-complete job is not presented as an accepted simulation unless the run evidence itself says so. This remains a local single-user utility, not an industrial scheduling platform.

## M5-R2R1 — GUI submission identity, atomic lock, and startup-failure recovery: completed

Every GUI job now freezes the configuration hash, frozen-source hashes, discovered COMSOL bin, discovered COMSOL version, and submission time. Before `execute_baseline`, the worker recomputes each identity and fails with `IDENTITY_CHANGED` before any run creation if one differs. An atomic `gui_jobs/active_job.lock` protects the final duplicate check, job record creation, and worker startup. Terminal workers release only their own lock; a failed worker start records `FAILED`, closes its redirected logs, and releases the lock. Terminal stale locks, or a missing-job lock with no recorded live worker PID, can be safely recovered, while long-running jobs are never timed out, terminated, or deleted automatically.

Fake-worker tests cover concurrent submission (one lock/Popen/job only), configuration/source/COMSOL identity drift with zero execution calls, startup failure recovery, normal and exceptional worker lock release, and protection against cross-job lock release. Job completion is still not an acceptance claim: the final state remains the created run's `state.json` and validation gates.
# CLOSEOUT-GIT-01 — technical freeze and local archive: completed

The workflow is functionally frozen. Closeout packages source, tests, templates, documentation, valid local GUI screenshots and sanitized examples while explicitly excluding COMSOL MPH models, immutable run evidence, raw results, logs, GUI operational state, local SQLite indexes, preferences and machine-specific configuration. The Git package remains local-only and does not include a COMSOL license or claim a general-purpose CAE product.

The GUI confirmation text reflects the current input P and h rather than a historic fixed case. Status semantics remain explicit: `ACCEPTED` means both physical and internal-reference regression gates passed; `PHYSICS_VALID_NO_REFERENCE` means a calculation completed with physical checks passing but no internal baseline. The 60 W / h=3000 GUI evidence belongs to the latter category, not an internally benchmarked or experimentally validated result.
