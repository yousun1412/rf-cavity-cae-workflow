from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import ValidationError

from .config import check_required_paths, load_config
from .campaign import write_campaign_plan
from .environment import ComsolEnvironment, discover_comsol
from .locate import locate_run
from .registry import build_registry, list_registry_runs, registry_stats
from .reporting import generate_reports
from .run_query import diagnostic_run_root, list_runs, resolve_run_reference
from .runner import DuplicateRunError, execute_baseline, write_reference_validation
from .state import RunStatus, load_state


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cae.py", description="Phase38 RF cavity CAE automation")
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate", help="validate configuration and paths")
    validate.add_argument("config", type=Path)
    validate.add_argument("--require-comsol", action="store_true")
    check = sub.add_parser("check-reference", help="validate frozen Phase38 CSV evidence without COMSOL")
    check.add_argument("config", type=Path)
    check.add_argument("--output", type=Path, default=Path("reference_validation.json"))
    run = sub.add_parser("run", help="run the isolated Phase38 40 W baseline")
    run.add_argument("config", type=Path)
    run.add_argument("--force", action="store_true", help="allow an otherwise rejected identical completed run")
    run.add_argument("--comsol-bin", help="one-run COMSOL discovery override; does not modify the configuration")
    listing = sub.add_parser("list", help="list saved runs")
    listing.add_argument("--diagnostic", action="store_true", help="list configs/runs diagnostic records instead of formal runs")
    for name, help_text in (("status", "show a saved run state"), ("report", "regenerate Markdown and HTML run reports")):
        command = sub.add_parser(name, help=help_text)
        command.add_argument("run", help="full run directory or run_id")
        command.add_argument("--diagnostic", action="store_true", help="resolve run_id under configs/runs")
    campaign = sub.add_parser("campaign", help="read-only multi-case campaign operations")
    campaign_sub = campaign.add_subparsers(dest="campaign_command", required=True)
    plan = campaign_sub.add_parser("plan", help="write a deterministic read-only campaign plan")
    plan.add_argument("campaign", type=Path)
    plan.add_argument("--output", type=Path, required=True)
    registry = sub.add_parser("registry", help="derived SQLite index of formal run evidence")
    registry_sub = registry.add_subparsers(dest="registry_command", required=True)
    build = registry_sub.add_parser("build", help="build a SQLite index from formal run evidence")
    build.add_argument("--output", type=Path, required=True)
    build.add_argument("--replace", action="store_true", help="atomically replace an existing registry after verification")
    stats = registry_sub.add_parser("stats", help="show derived registry summary")
    stats.add_argument("--db", type=Path, required=True)
    registry_list = registry_sub.add_parser("list", help="list indexed runs")
    registry_list.add_argument("--db", type=Path, required=True)
    registry_list.add_argument("--status")
    registry_list.add_argument("--workflow-mode")
    doctor = sub.add_parser("doctor", help="discover and verify a COMSOL executable environment without solving")
    doctor.add_argument("--comsol-bin")
    doctor.add_argument("--project-config", type=Path)
    doctor.add_argument("--json", action="store_true")
    locate = sub.add_parser("locate", help="locate existing run evidence without opening or modifying files")
    locate.add_argument("run", help="run_id or complete run directory within the selected root")
    locate.add_argument("--diagnostic", action="store_true", help="resolve under configs/runs diagnostic evidence")
    locate.add_argument("--json", action="store_true")
    return parser


def _workflow_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _run_root(diagnostic: bool) -> Path:
    root = _workflow_root()
    return diagnostic_run_root(root) if diagnostic else root / "runs"


def _print_run_list(records: list) -> None:
    print("run_id\tstatus\tcreated_at\tconfig_hash\tmax_delta_temperature_k\tmax_displacement_um\tdetuning_khz")
    for record in records:
        metrics = record.state.metrics
        print("\t".join([record.state.run_id, str(record.state.status), record.state.created_at, record.state.config_hash, str(metrics.get("max_delta_temperature_k", "-")), str(metrics.get("max_displacement_um", "-")), str(metrics.get("detuning_khz", "-"))]))


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "validate":
            config = load_config(args.config)
            missing = check_required_paths(config, args.require_comsol)
            if missing:
                print("INVALID")
                for item in missing:
                    print(f"- missing {item}")
                return 2
            print("VALID")
            print(json.dumps(config.model_dump(mode="json"), ensure_ascii=False, indent=2))
            return 0
        if args.command == "check-reference":
            config = load_config(args.config)
            missing = check_required_paths(config, False)
            if missing:
                for item in missing:
                    print(f"missing {item}")
                return 2
            summary = write_reference_validation(config, args.output.resolve())
            print(f"physics_passed={summary.physics_passed}")
            print(f"regression_passed={summary.regression_passed}")
            print(f"output={args.output.resolve()}")
            return 0 if summary.physics_passed and summary.regression_passed else 3
        if args.command == "run":
            config = load_config(args.config)
            missing = check_required_paths(config, False)
            if missing:
                for item in missing:
                    print(f"missing {item}")
                return 2
            environment = discover_comsol(comsol_bin=args.comsol_bin, project_config=args.config)
            if not environment.found or environment.bin_directory is None:
                print("ERROR: COMSOL environment was not found")
                for diagnostic in environment.diagnostics:
                    print(f"- {diagnostic}")
                return 2
            run_dir, state = execute_baseline(config, force=args.force, comsol_bin_override=Path(environment.bin_directory))
            reports = generate_reports(run_dir)
            print(f"run_id={state.run_id}")
            print(f"status={state.status}")
            print(f"run_dir={run_dir}")
            print(f"report_markdown={reports.markdown}")
            print(f"report_html={reports.html}")
            return 0 if state.status in {
                RunStatus.ACCEPTED,
                RunStatus.PHYSICS_VALID_NO_REFERENCE,
            } else 3
        if args.command == "list":
            _print_run_list(list_runs(_run_root(args.diagnostic)))
            return 0
        if args.command == "status":
            run_dir = resolve_run_reference(args.run, _run_root(args.diagnostic))
            state = load_state(run_dir / "state.json")
            print(json.dumps(state.model_dump(mode="json"), ensure_ascii=False, indent=2))
            return 0
        if args.command == "report":
            run_dir = resolve_run_reference(args.run, _run_root(args.diagnostic))
            reports = generate_reports(run_dir)
            print(f"markdown={reports.markdown}")
            print(f"html={reports.html}")
            return 0
        if args.command == "campaign" and args.campaign_command == "plan":
            plan = write_campaign_plan(args.campaign, args.output)
            print(f"campaign_id={plan['campaign_id']}")
            print(f"campaign_hash={plan['campaign_hash']}")
            print(f"case_count={plan['case_count']}")
            for case in plan["cases"]:
                print(f"case={case['case_id']} decision={case['decision']} matched_run_id={case['matched_run_id']}")
            print(f"output={( _workflow_root() / args.output).resolve()}")
            return 0
        if args.command == "registry" and args.registry_command == "build":
            stats = build_registry(args.output, replace=args.replace)
            print(json.dumps(stats, ensure_ascii=False, indent=2))
            print(f"output={(_workflow_root() / args.output).resolve()}")
            return 0
        if args.command == "registry" and args.registry_command == "stats":
            print(json.dumps(registry_stats(args.db), ensure_ascii=False, indent=2))
            return 0
        if args.command == "registry" and args.registry_command == "list":
            rows = list_registry_runs(args.db, status=args.status, workflow_mode=args.workflow_mode)
            print("run_id\tstatus\tP_W\th_W_m2K\tmax_delta_temperature_K\tmax_displacement_um\tdetuning_kHz\tupdated_at")
            for row in rows:
                print("\t".join(str(row[key]) for key in ("run_id", "status", "requested_power_W", "requested_h_W_m2K", "max_delta_temperature_K", "max_displacement_um", "detuning_kHz", "updated_at")))
            return 0
        if args.command == "doctor":
            environment = discover_comsol(comsol_bin=args.comsol_bin, project_config=args.project_config)
            if args.json:
                print(json.dumps(environment.to_dict(), ensure_ascii=False, indent=2))
            else:
                _print_doctor(environment)
            return 0 if environment.found and environment.version is not None else 3
        if args.command == "locate":
            payload = locate_run(args.run, _run_root(args.diagnostic), _workflow_root(), diagnostic=args.diagnostic)
            if args.json:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
            else:
                _print_locate(payload)
            return 0
    except DuplicateRunError as exc:
        print(f"DUPLICATE_COMPLETED: {exc}")
        return 4
    except (ValidationError, ValueError, OSError, RuntimeError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}")
        return 2
    return 1


def _print_doctor(environment: ComsolEnvironment) -> None:
    status = "OK" if environment.found else "NOT FOUND"
    print(f"Python              OK {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
    print(f"Platform            OK {environment.platform}")
    print(f"COMSOL source       {status} {environment.source or '-'}")
    print(f"COMSOL bin          {status} {environment.bin_directory or '-'}")
    print(f"comsolbatch         {'OK' if environment.batch_command else 'NOT FOUND'}")
    print(f"comsolcompile       {'OK' if environment.compile_command else 'NOT FOUND'}")
    print(f"COMSOL version      {'OK ' + environment.version if environment.version else 'FAILED'}")
    print("License check       NOT RUN")
    print("Model solve         NOT RUN")
    for diagnostic in environment.diagnostics:
        print(f"Diagnostic          {diagnostic}")


def _print_locate(payload: dict) -> None:
    print(f"run_id              {payload['run_id']}")
    print(f"diagnostic          {payload['diagnostic']}")
    for name, value in payload.items():
        if name in {"run_id", "diagnostic", "result_files"}:
            continue
        print(f"{name}              {value['relative_path']} exists={value['exists']}")
    for item in payload["result_files"]:
        print(f"result_files.{item['name']}  {item['relative_path']} exists={item['exists']}")
