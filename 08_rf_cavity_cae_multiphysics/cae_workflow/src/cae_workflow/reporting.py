from __future__ import annotations

import json
from dataclasses import dataclass
from html import escape
from pathlib import Path

from .state import RunState, load_state


_COMPLETED_STATUSES = {
    "ACCEPTED",
    "PHYSICS_VALID_NO_REFERENCE",
    "PHYSICS_VALID_BUT_REGRESSION_DRIFT",
}


@dataclass(frozen=True)
class ReportPaths:
    markdown: Path
    html: Path


def _validation(run_dir: Path) -> dict | None:
    path = run_dir / "validation.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _failed_stage(state: RunState) -> str | None:
    return next((name for name, status in state.stages.items() if status == "FAILED"), None)


def solver_root_cause_evidence(run_dir: Path) -> str | None:
    """Return the last solver-declared failure without changing the raw batch log."""
    batch_log = run_dir / "logs" / "comsolbatch.log"
    if not batch_log.is_file():
        return None
    failures = [
        line.strip()
        for line in batch_log.read_text(encoding="utf-8", errors="replace").splitlines()
        if "P13A2_FAILURE" in line
    ]
    return failures[-1] if failures else None


def _solver_convergence_event(run_dir: Path) -> str | None:
    batch_log = run_dir / "logs" / "comsolbatch.log"
    if not batch_log.is_file():
        return None
    events = []
    for line in batch_log.read_text(encoding="utf-8", errors="replace").splitlines():
        normalized = line.strip()
        if "P13A2_CONVERGED" in normalized:
            events.append(normalized)
        elif (
            "P13A2_ITERATION" in normalized
            and "iteration=3" in normalized
            and "gate=true" in normalized
            and "streak=2" in normalized
        ):
            events.append(normalized)
    return events[-1] if events else None


def _metrics_availability(state: RunState, convergence_event: str | None) -> str:
    if state.metrics:
        return "All available metrics are shown above; unavailable metrics were not produced by the failed stage."
    if convergence_event:
        return (
            "No validated thermal, structural, RF, or Qsh metrics were obtained. "
            f"The batch log printed the iteration-3 convergence event `{convergence_event}`, but the required formal CSV was not written; "
            "those log values cannot be extracted or claimed as verified metrics."
        )
    return "No validated thermal, structural, RF, or Qsh metrics were obtained."


def _claim_boundary(state: RunState) -> list[str]:
    parameterization = state.parameterization
    power = parameterization.get("requested_power_W", 40)
    hconv = parameterization.get("requested_h_W_m2K", 2000)
    boundary = [
        f"This report is limited to the current simplified axisymmetric model, fixed {power} W total power, h={hconv} W/(m^2*K) equivalent cooling, and specified structural constraints.",
        "It is not a conclusion about a physical HALF cavity, real water channels, three-dimensional installation structure, or engineering sign-off.",
    ]
    if parameterization.get("regression_baseline") == "unavailable":
        boundary.insert(0, "This is a first calculation for an unknown condition: physics checks may pass, but no internal regression baseline is available.")
    return boundary


def _run_title(state: RunState) -> str:
    if state.workflow_mode == "m3_parameterized":
        power = state.parameterization.get("requested_power_W", "unknown")
        hconv = state.parameterization.get("requested_h_W_m2K", "unknown")
        return f"RF Cavity Automated Run: {state.run_id} ({power} W, h={hconv} W/(m^2*K))"
    return f"RF Cavity Automated Run: {state.run_id}"


def generate_report(run_dir: Path) -> Path:
    state: RunState = load_state(run_dir / "state.json")
    validation = _validation(run_dir)
    root_cause = solver_root_cause_evidence(run_dir) if state.status == "FAILED_EXECUTION" else None
    convergence_event = _solver_convergence_event(run_dir) if state.status == "FAILED_EXECUTION" else None
    lines = [
        f"# {_run_title(state)}",
        "",
        f"- Status: `{state.status}`",
        f"- Created: `{state.created_at}`",
        f"- Updated: `{state.updated_at}`",
        f"- Configuration hash: `{state.config_hash}`",
        f"- Workflow mode: `{state.workflow_mode}`",
        "- Source hashes:",
        *[f"  - `{name}`: `{value}`" for name, value in state.source_hashes.items()],
        "",
        "## Stage status",
        "",
        "| Stage | Status |",
        "|---|---|",
        *[f"| `{name}` | `{status}` |" for name, status in state.stages.items()],
        "",
        "## Key metrics",
        "",
    ]
    if state.parameterization:
        lines.extend(["- Parameterization:", *[f"  - `{name}`: `{value}`" for name, value in state.parameterization.items()], ""])
    if state.metrics:
        lines.extend(["| Metric | Value |", "|---|---:|", *[f"| `{name}` | `{value}` |" for name, value in state.metrics.items()]])
    else:
        lines.append("No validated metrics are available.")
    if state.error or str(state.status) not in _COMPLETED_STATUSES:
        lines.extend(
            [
                "",
                "## Failure diagnosis",
                "",
                f"- Recorded failed stage: `{_failed_stage(state) or 'validation/status evaluation'}`",
                f"- Solver/root-cause evidence: `{root_cause or 'No P13A2_FAILURE entry was found in logs/comsolbatch.log.'}`",
                f"- Wrapper/downstream error: `{state.error or 'The recorded status is not a completed calculation status.'}`",
                f"- Metrics availability: {_metrics_availability(state, convergence_event)}",
                "- The recorded stage classification is historical state and is not modified by this report.",
            ]
        )
    if validation:
        for title, key in (("Physics gates", "physics_gates"), ("Regression gates", "regression_gates")):
            lines.extend(["", f"## {title}", "", "| Gate | Result | Actual | Expected |", "|---|---|---|---|"])
            gates = validation.get(key, [])
            if not gates and key == "regression_gates":
                lines.append("| `unavailable` | N/A | no internal baseline | unknown condition |")
            else:
                lines.extend(f"| `{gate['name']}` | {'PASS' if gate['passed'] else 'FAIL'} | {gate['actual']} | {gate['expected']} |" for gate in gates)
    lines.extend(["", "## Claim boundary", "", *_claim_boundary(state), ""])
    path = run_dir / "report" / "report.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def _html_table(headers: list[str], rows: list[list[object]]) -> str:
    head = "".join(f"<th>{escape(header)}</th>" for header in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(value))}</td>" for value in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def generate_html_report(run_dir: Path) -> Path:
    state = load_state(run_dir / "state.json")
    validation = _validation(run_dir)
    root_cause = solver_root_cause_evidence(run_dir) if state.status == "FAILED_EXECUTION" else None
    convergence_event = _solver_convergence_event(run_dir) if state.status == "FAILED_EXECUTION" else None
    parts = [
        "<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
        f"<title>{escape(_run_title(state))}</title>",
        "<style>body{font-family:system-ui,sans-serif;margin:2rem;max-width:1100px}table{border-collapse:collapse;margin:.5rem 0 1.5rem}th,td{border:1px solid #999;padding:.35rem .55rem;text-align:left}th{background:#eee}code{white-space:pre-wrap}</style></head><body>",
        f"<h1>{escape(_run_title(state))}</h1>",
        "<h2>Status</h2>", _html_table(["Field", "Value"], [["Status", state.status], ["Created", state.created_at], ["Updated", state.updated_at]]),
        "<h2>Input identity</h2>", _html_table(["Field", "Value"], [["Configuration hash", state.config_hash], *[[name, value] for name, value in state.source_hashes.items()]]),
        "<h2>Workflow parameterization</h2>", _html_table(["Field", "Value"], [["Workflow mode", state.workflow_mode], *[[name, value] for name, value in state.parameterization.items()]]),
        "<h2>Stage status</h2>", _html_table(["Stage", "Status"], [[name, status] for name, status in state.stages.items()]),
        "<h2>Key metrics</h2>", _html_table(["Metric", "Value"], [[name, value] for name, value in state.metrics.items()]) if state.metrics else "<p>No validated metrics are available.</p>",
    ]
    if state.error or str(state.status) not in _COMPLETED_STATUSES:
        parts.extend(
            [
                "<h2>Failure diagnosis</h2>",
                _html_table(
                    ["Field", "Value"],
                    [
                        ["Recorded failed stage", _failed_stage(state) or "validation/status evaluation"],
                        ["Solver/root-cause evidence", root_cause or "No P13A2_FAILURE entry was found in logs/comsolbatch.log."],
                        ["Wrapper/downstream error", state.error or "The recorded status is not a completed calculation status."],
                        ["Metrics availability", _metrics_availability(state, convergence_event)],
                        ["Historical state", "The recorded stage classification is historical state and is not modified by this report."],
                    ],
                ),
            ]
        )
    if validation:
        for title, key in (("Physics gates", "physics_gates"), ("Regression gates", "regression_gates")):
            gates = validation.get(key, [])
            rows = [[gate["name"], "PASS" if gate["passed"] else "FAIL", gate["actual"], gate["expected"]] for gate in gates]
            if key == "regression_gates" and not rows:
                rows = [["unavailable", "N/A", "no internal baseline", "unknown condition"]]
            parts.extend([f"<h2>{title}</h2>", _html_table(["Gate", "Result", "Actual", "Expected"], rows)])
    parts.extend(["<h2>Claim boundary</h2>", *[f"<p>{escape(item)}</p>" for item in _claim_boundary(state)], "</body></html>"])
    path = run_dir / "report" / "report.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


def generate_reports(run_dir: Path) -> ReportPaths:
    return ReportPaths(markdown=generate_report(run_dir), html=generate_html_report(run_dir))
