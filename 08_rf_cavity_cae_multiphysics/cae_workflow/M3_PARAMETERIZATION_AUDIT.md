# M3-R1A parameterization audit

Status: audit only. No parameterized COMSOL solve was run, and all Phase38 Java, MPH, CSV, results, and reports remain frozen evidence.

## Evidence basis

The read-only COMSOL 6.4 audit loaded `models/phase38_p5r1_native_ibc_40w_structural.mph`, printed API metadata, then removed the in-memory model. It did not solve, mesh, or save. See `audit/M3ReadOnlyThermalFeatureAudit.java` and `audit/m3_readonly_comsolbatch.log`.

## Total power P

The frozen P13A2 Java has four `40`-related occurrences: the class name, the input-MPH filename, and two numeric expressions. Only the first numeric expression changes physics.

| Classification | Frozen code expression | Consequence of controlled P |
|---|---|---|
| Physical heat-flux injection | `pw=40*fr[RF[i]]; ... set("q0",(pw/A[i])+"[W/m^2]")` | Replace both uses of `40` with one validated `total_power_W`; this sets all 26 segmented heat fluxes. |
| Mapping/audit output | `power_W=40*fr[RF[i]]` | Replace with the same `total_power_W` so the audit records the actual applied power. |
| Closure check independent of P | `fraction closure` checks `sum(fr)=1`; PIN/POUT uses applied `ht.q0` | Keep the fraction check; compare mapped-power sum and PIN to controlled P rather than a literal 40 W. |
| Identifier only | `ComsolPhase38P13A2Fixed40WOuterLoop` | Rename only in a generated workspace copy if needed; it has no physical effect. |
| Frozen input filename only | `phase38_p5r1_native_ibc_40w_structural.mph` | The P13A2 flow disables its legacy `p4r1q1..26` heat-source features before creating controlled sources; the filename is provenance, not the applied P. |

The `qread()` path obtains native `IntLine(emw.Qsh)` values and normalizes them by their own total. These fractions, the RF→thermal keyed mapping, the 26 areas, and the cold-RF mode-selection rule are not heat-power inputs and must not be scaled with P. `initial()` only reads the existing cold zero-deformation RF model and its stored solution; it does not apply P.

Workflow-level 40 W references are M1 guards and frozen-reference expectations: `configs/baseline_40w.yaml` provides `total_power: "40[W]"`; `src/cae_workflow/config.py` rejects non-40-W M1 configurations; `src/cae_workflow/reference.py` expects `mapped_power = 40 W ± 1e-8 W`; and `src/cae_workflow/reporting.py` describes the fixed-40-W claim boundary. They are not Phase38 heat-flux injection points. A future M3 configuration path must keep those baseline semantics unchanged and give non-baseline runs a separate expected mapped-power value.

## Equivalent convection coefficient h

Read-only COMSOL API evidence identifies the active equivalent-cooling path in the current thermal-structural input model:

| Field | Confirmed value |
|---|---|
| Physics interface | `comp1/ht`, type `HeatTransfer` |
| Feature tag / type | `conv` / `HeatFluxBoundary` |
| Feature properties | `HeatFluxType=ConvectiveHeatFlux`; `h=hconv`; `Text=T_ext` |
| Model parameter and baseline | `hconv=2000[W/(m^2*K)]` |
| Boundary selection | `[2,6,7,8,9,10,13,14,17,18,21,22,25,26,29,30,35,36,39,40,43,44,49,50,51,52,53,54]` |

The audited model also contains the 26 source features `p4r1q1` through `p4r1q26`, each of type `HeatFluxBoundary`, on the separate RF→thermal mapped walls. P13A2 disables these source features and creates its own per-iteration source features; it does not disable `conv`. Therefore h must be injected through the model parameter `hconv` before `stdht.run()`, not by guessing a feature property. This is corroborated by `ComsolPhase38P8AThermalStructuralSensitivity.java`, which calls `m.param().set("hconv", H[c]+"[W/(m^2*K)]")` before its thermal study.

## Parameter contract

The machine-readable contract is `configs/m3_parameter_contract.json`.

| Parameter | External / internal unit | Baseline | First planned range | Injection |
|---|---|---:|---:|---|
| `total_power` | W / W | 40 W | 20–80 W | Generated workspace Java: `pw=total_power_W*fr[RF[i]]`, then `q0=pw/A[i]`. |
| `equivalent_convection_coefficient` | W/(m²·K) / W/(m²·K) | 2000 | 1000–4000 | Generated workspace Java: `m.param().set("hconv", ...)` before `stdht.run()`. |

These are planned scan bounds, not real-device operating ranges. Inputs must be explicit finite quantity strings with compatible units; values outside the listed first range are rejected before a run directory is created.

## Dependencies and reuse

| Change | Theoretical reuse | First-version actual strategy |
|---|---|---|
| P only | Cold RF and initial zero-deformation native-Qsh fractions are independent of heat amplitude and may be reused if the frozen RF model, mesh, material, and tracking rule are unchanged. | Reuse the frozen cold model/initial fraction evaluation, but execute the complete segmented heat → structure → contour → hot-RF → Qsh outer loop with all gates. |
| h only | Cold RF and initial zero-deformation native-Qsh fractions may be reused for the same reason. | Reuse the frozen cold model/initial fraction evaluation, but execute the complete outer loop with all gates. |
| Either P or h | Thermal, structural, 27-point contour, hot RF, and re-extracted deformed Qsh must be recomputed. | Do not shortcut those stages. The current P13A2 Java is a large monolith, so a full outer-loop execution is the safer first implementation. |

## Injection design for the next implementation only

Do not edit the frozen Java. In each run workspace, create a generated Java copy from a versioned template with two exact placeholders, for example `__M3_TOTAL_POWER_W__` and `__M3_HCONV_W_M2K__`. Replace each placeholder exactly once after unit parsing and numeric-range validation; fail if either placeholder count is not one. The generated copy should define one `TOTAL_POWER_W` constant and set `hconv` once before each thermal study. The same `TOTAL_POWER_W` must drive the 26 heat-flux expressions, mapping `power_W`, mapped-power closure expectation, and report metadata. Do not use broad string substitution on `40` or `2000`.

Minimum next-implementation files: a new M3 template/copy mechanism in `src/cae_workflow/runner.py`, a new non-baseline configuration schema/path in `src/cae_workflow/config.py`, run/report metadata handling, validation expected-power plumbing in `src/cae_workflow/reference.py`, and focused no-COMSOL tests. The frozen M1 configuration, Java, models, and reference evidence stay unchanged.

## Required gates

For each allowed future parameter case: fraction sum equals one; 26 mapped powers sum to controlled P; PIN/POUT relative error is at most `1e-9`; the zero-temperature structural smoke test passes; Qsh is finite/nonzero; tracked-mode correlation is at least `0.99`; and the existing outer-loop criterion passes. For h, additionally verify that `conv` is active and retains the audited selection.

## Audit limitation

This audit establishes injection locations and dependencies only. It establishes no response at 20–80 W or 1000–4000 W/(m²·K), and does not claim any real-device operating range or engineering conclusion.
