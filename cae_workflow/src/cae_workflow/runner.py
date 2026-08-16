from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from .config import WorkflowConfig
from .hashing import sha256_file, sha256_json
from .identity import portable_config_identity
from .reference import ValidationSummary, validate_baseline_outputs
from .run_query import RunRecord, find_accepted_duplicate
from .state import RunState, RunStatus, new_run_state


class WorkflowError(RuntimeError):
    pass


class DuplicateRunError(WorkflowError):
    def __init__(self, record: RunRecord):
        self.record = record
        super().__init__(
            "identical completed run already exists: "
            f"run_id={record.state.run_id}; run_dir={record.run_dir}; "
            f"report={record.run_dir / 'report' / 'report.md'}"
        )


def _run_id(name: str, config_hash: str) -> str:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return f"{timestamp}_{name}_{config_hash[:8]}"


def _config_identity(config: WorkflowConfig) -> dict:
    return portable_config_identity(config)


def source_hashes(config: WorkflowConfig) -> dict[str, str]:
    paths = config.resolve_paths()
    hashes = {
        "java": sha256_file(paths.java),
        "cold_rf_model": sha256_file(paths.cold_rf_model),
        "thermal_structural_model": sha256_file(paths.thermal_structural_model),
    }
    if config.workflow_mode == "m3_parameterized":
        if paths.parameterized_template is None:
            raise WorkflowError("M3 template path is missing")
        hashes["m3_template"] = sha256_file(paths.parameterized_template)
    return hashes


def create_run(config: WorkflowConfig, force: bool = False) -> tuple[Path, RunState]:
    config_hash = sha256_json(_config_identity(config))
    paths = config.resolve_paths()
    frozen_source_hashes = source_hashes(config)
    duplicate = find_accepted_duplicate(
        paths.run_root,
        config_hash,
        frozen_source_hashes,
        _config_identity(config),
    )
    if duplicate and not force:
        raise DuplicateRunError(duplicate)
    run_id = _run_id(config.name, config_hash)
    run_dir = paths.run_root / run_id
    if run_dir.exists():
        raise WorkflowError(f"运行目录已存在，拒绝覆盖: {run_dir}")
    for relative in (
        "inputs",
        "workspace/models",
        "workspace/results",
        "workspace/tools",
        "logs",
        "report",
    ):
        (run_dir / relative).mkdir(parents=True, exist_ok=False)
    parameterization = {}
    if config.workflow_mode == "m3_parameterized":
        parameterization = {"requested_power_W": config.total_power_w, "requested_h_W_m2K": config.hconv_w_m2k, "template_sha256": frozen_source_hashes["m3_template"], "parameter_audit_csv": "workspace/results/phase38_m3_parameter_audit.csv"}
        if config.regression is None:
            parameterization["regression_baseline"] = "unavailable"
    state = new_run_state(run_id, config.name, config_hash, frozen_source_hashes, config.workflow_mode, parameterization)
    state.save(run_dir / "state.json")
    resolved_payload = {
        "config": config.model_dump(mode="json"),
        "resolved_paths": config.resolve_paths().model_dump(mode="json"),
    }
    (run_dir / "resolved_config.json").write_text(
        json.dumps(resolved_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return run_dir, state


def _isolated_java(source: str, isolated_root: Path) -> str:
    normalized_root = isolated_root.resolve().as_posix().rstrip("/") + "/"
    pattern = r'static final String R="[^"]+",P="p13a2_";'
    replacement = f'static final String R="{normalized_root}",P="p13a2_";'
    patched, count = re.subn(pattern, replacement, source, count=1)
    if count != 1:
        raise WorkflowError("无法在P13A2 Java源文件中定位项目根路径常量")
    return patched


def prepare_legacy_workspace(config: WorkflowConfig, run_dir: Path) -> Path:
    paths = config.resolve_paths()
    workspace = run_dir / "workspace"
    shutil.copy2(
        paths.cold_rf_model,
        workspace / "models" / paths.cold_rf_model.name,
    )
    shutil.copy2(
        paths.thermal_structural_model,
        workspace / "models" / paths.thermal_structural_model.name,
    )
    target_java = workspace / "tools" / paths.java.name
    target_java.write_text(
        _isolated_java(paths.java.read_text(encoding="utf-8"), workspace),
        encoding="utf-8",
    )
    return target_java


_M3_POWER_TOKEN = "**M3_TOTAL_POWER_W**"
_M3_H_TOKEN = "**M3_HCONV_W_M2K**"


def _render_m3_parameters(config: WorkflowConfig) -> str:
    template = config.resolve_paths().parameterized_template
    if template is None:
        raise WorkflowError("M3 template path is missing")
    text = template.read_text(encoding="utf-8")
    for token in (_M3_POWER_TOKEN, _M3_H_TOKEN):
        if text.count(token) != 1:
            raise WorkflowError(f"M3 template token must occur exactly once: {token}")
    rendered = text.replace(_M3_POWER_TOKEN, f"{config.total_power_w:.17g}")
    rendered = rendered.replace(_M3_H_TOKEN, f"{config.hconv_w_m2k:.17g}")
    if _M3_POWER_TOKEN in rendered or _M3_H_TOKEN in rendered:
        raise WorkflowError("M3 template rendering left an unresolved token")
    return rendered


def prepare_m3_workspace(config: WorkflowConfig, run_dir: Path) -> Path:
    paths = config.resolve_paths()
    workspace = run_dir / "workspace"
    for model in (paths.cold_rf_model, paths.thermal_structural_model):
        shutil.copy2(model, workspace / "models" / model.name)
    source = paths.java.read_text(encoding="utf-8")
    rendered = _render_m3_parameters(config)
    substitutions = [
        ("import com.comsol.model.*;import com.comsol.model.util.*;", "import com.comsol.model.*;import com.comsol.model.util.*;import com.comsol.model.physics.*;"),
        ("public class ComsolPhase38P13A2Fixed40WOuterLoop{", "public class ComsolPhase38M3ParameterizedOuterLoop{" + rendered),
        ("double pw=40*fr[RF[i]]", "double pw=TOTAL_POWER_W*fr[RF[i]]"),
        ("f(40*fr[RF[i]])", "f(TOTAL_POWER_W*fr[RF[i]])"),
        ("static final ArrayList<String>I=new ArrayList<String>(),M=new ArrayList<String>(),Q=new ArrayList<String>(),X=new ArrayList<String>();", "static final ArrayList<String>I=new ArrayList<String>(),M=new ArrayList<String>(),Q=new ArrayList<String>(),X=new ArrayList<String>(),D=new ArrayList<String>();static final int[] CONV={2,6,7,8,9,10,13,14,17,18,21,22,25,26,29,30,35,36,39,40,43,44,49,50,51,52,53,54};static String sel(int[]a){StringBuilder b=new StringBuilder();for(int i=0;i<a.length;i++){if(i>0)b.append('|');b.append(a[i]);}return b.toString();}"),
        ("static Object[] thermal(double[]fr,int it)throws Exception{Model m=ModelUtil.load(P+\"th\"+it,R+\"models/phase38_p5r1_native_ibc_40w_structural.mph\");try{", "static void coolaudit(Model m,int it){try{m.param().set(\"hconv\",HCONV_W_M2K+\"[W/(m^2*K)]\");Physics ht=m.component(\"comp1\").physics(\"ht\");PhysicsFeature c=ht.feature(\"conv\");int[] s=c.selection().entities();if(!\"HeatFluxBoundary\".equals(c.getType())||!\"ConvectiveHeatFlux\".equals(c.getString(\"HeatFluxType\"))||!\"hconv\".equals(c.getString(\"h\"))||!c.isActive()||!Arrays.equals(s,CONV)||!m.param().get(\"hconv\").equals(HCONV_W_M2K+\"[W/(m^2*K)]\"))throw new RuntimeException(\"conv audit failed\");row(D,\"pre_solve\",Integer.toString(it),f(TOTAL_POWER_W),f(HCONV_W_M2K),m.param().get(\"hconv\"),\"conv\",c.getType(),Boolean.toString(c.isActive()),Integer.toString(s.length),sel(s),\"\",\"\",\"\",\"\",\"\",\"PASS\");}catch(Exception e){row(D,\"pre_solve\",Integer.toString(it),f(TOTAL_POWER_W),f(HCONV_W_M2K),\"<unavailable>\",\"conv\",\"<unavailable>\",\"false\",\"0\",\"\",\"\",\"\",\"\",\"\",\"FAIL:\"+e);throw new RuntimeException(e);}}static Object[] thermal(double[]fr,int it)throws Exception{Model m=ModelUtil.load(P+\"th\"+it,R+\"models/phase38_p5r1_native_ibc_40w_structural.mph\");try{coolaudit(m,it);"),
        ("if(Math.abs(fs-1)>1e-12)throw new RuntimeException(\"fraction closure\");", "if(Math.abs(fs-1)>1e-12)throw new RuntimeException(\"fraction closure\");if(Math.abs(fs*TOTAL_POWER_W-TOTAL_POWER_W)>1e-9)throw new RuntimeException(\"mapped power closure\");"),
        ("if(Math.abs(sm)>1e-12)throw new RuntimeException(\"structural smoke\");", "if(Math.abs(sm)>1e-12)throw new RuntimeException(\"structural smoke\");row(D,\"iteration\",Integer.toString(it),f(TOTAL_POWER_W),f(HCONV_W_M2K),m.param().get(\"hconv\"),\"conv\",\"HeatFluxBoundary\",\"true\",\"28\",sel(CONV),f(fs*TOTAL_POWER_W),f(pin),f(pout),f(bal),f(sm),\"PASS\");"),
        ("static void write()throws Exception{", "static void write()throws Exception{Files.write(Paths.get(R+\"results/phase38_m3_parameter_audit.csv\"),D);"),
        ("X.add(\"record_type,iteration,index,r_m,z_m,u_m,w_m\");try{", "X.add(\"record_type,iteration,index,r_m,z_m,u_m,w_m\");D.add(\"record_type,iteration,requested_power_W,requested_h_W_m2K,effective_hconv,conv_tag,conv_type,conv_active,selection_count,selection,mapped_power_W,PIN_W,POUT_W,balance,zero_smoke_max_displacement_m,status\");try{"),
    ]
    for old, new in substitutions:
        count = source.count(old)
        if count != 1:
            raise WorkflowError(f"M3 exact source substitution count={count} for audited fragment")
        source = source.replace(old, new, 1)
    source = _isolated_java(source, workspace)
    target = workspace / "tools" / "ComsolPhase38M3ParameterizedOuterLoop.java"
    target.write_text(source, encoding="utf-8")
    return target


def prepare_comsol_preferences(run_dir: Path) -> Path:
    preferences = run_dir / "comsol_prefs"
    preferences.mkdir(parents=True, exist_ok=False)
    content = (
        "security.comsol.allowbatch=on\n"
        "security.external.enable=on\n"
        "security.external.filepermission=full\n"
    )
    (preferences / "comsol.prefs").write_text(content, encoding="utf-8")
    (preferences / "comsolserver.prefs").write_text(content, encoding="utf-8")
    return preferences


def _execute(
    command: list[str],
    cwd: Path,
    log_path: Path,
    timeout_seconds: int,
) -> None:
    with log_path.open("w", encoding="utf-8") as log:
        completed = subprocess.run(
            command,
            cwd=cwd,
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    if completed.returncode != 0:
        raise WorkflowError(
            f"命令失败(returncode={completed.returncode}): {' '.join(command)}"
        )


def _result_paths(root: Path) -> tuple[Path, Path, Path]:
    results = root / "results"
    return (
        results / "phase38_p13a2_iteration_status.csv",
        results / "phase38_p13a2_loss_mapping_audit.csv",
        results / "phase38_p13a2_qsh_audit.csv",
    )


def _m3_parameter_audit_path(run_dir: Path) -> Path:
    return run_dir / "workspace" / "results" / "phase38_m3_parameter_audit.csv"


def _ensure_legacy_outputs(run_dir: Path, batch_log: Path) -> None:
    required = _result_paths(run_dir / "workspace")
    log_text = batch_log.read_text(encoding="utf-8", errors="replace")
    if "P13A2_FAILURE" in log_text:
        failure = [
            line for line in log_text.splitlines() if "P13A2_FAILURE" in line
        ][-1]
        raise WorkflowError(f"COMSOL Java阶段报告失败: {failure}")
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise WorkflowError(f"COMSOL退出但缺少必需输出: {missing}")


def validate_run_outputs(
    config: WorkflowConfig,
    run_dir: Path,
) -> ValidationSummary:
    iteration, mapping, qsh = _result_paths(run_dir / "workspace")
    audit = _m3_parameter_audit_path(run_dir) if config.workflow_mode == "m3_parameterized" else None
    return validate_baseline_outputs(config, iteration, mapping, qsh, parameter_audit_csv=audit)


def validate_frozen_reference(config: WorkflowConfig) -> ValidationSummary:
    paths = config.resolve_paths()
    return validate_baseline_outputs(
        config,
        paths.reference_iteration_csv,
        paths.reference_mapping_csv,
        paths.reference_qsh_csv,
    )


def execute_baseline(
    config: WorkflowConfig,
    force: bool = False,
    comsol_bin_override: Path | None = None,
) -> tuple[Path, RunState]:
    run_dir, state = create_run(config, force=force)
    state.status = RunStatus.PREFLIGHT
    state.stages["preflight"] = "RUNNING"
    state.save(run_dir / "state.json")
    try:
        java_path = prepare_m3_workspace(config, run_dir) if config.workflow_mode == "m3_parameterized" else prepare_legacy_workspace(config, run_dir)
        preferences = prepare_comsol_preferences(run_dir)
        state.stages["preflight"] = "SUCCEEDED"
        state.status = RunStatus.RUNNING
        state.stages["legacy_p13a2"] = "RUNNING"
        state.save(run_dir / "state.json")

        paths = config.resolve_paths()
        execution_bin = comsol_bin_override or paths.comsol_bin
        compile_exe = execution_bin / "comsolcompile.exe"
        batch_exe = execution_bin / "comsolbatch.exe"
        timeout = config.execution.timeout_minutes * 60
        _execute(
            [str(compile_exe), str(java_path)],
            java_path.parent,
            run_dir / "logs" / "compile.log",
            timeout,
        )
        class_path = java_path.with_suffix(".class")
        batch_log = run_dir / "logs" / "comsolbatch.log"
        _execute(
            [
                str(batch_exe),
                "-prefsdir",
                str(preferences),
                "-inputfile",
                str(class_path),
            ],
            java_path.parent,
            batch_log,
            timeout,
        )
        _ensure_legacy_outputs(run_dir, batch_log)
        if config.workflow_mode == "m3_parameterized" and not _m3_parameter_audit_path(run_dir).exists():
            raise WorkflowError("M3 parameter audit CSV is missing")
        state.stages["legacy_p13a2"] = "SUCCEEDED"
        state.status = RunStatus.VALIDATING
        state.stages["validation"] = "RUNNING"
        state.save(run_dir / "state.json")

        summary = validate_run_outputs(config, run_dir)
        state.metrics = summary.metrics.to_dict()
        state.stages["validation"] = "SUCCEEDED"
        state.status = status_from_validation(summary)
        _write_validation_json(run_dir, summary)
        state.save(run_dir / "state.json")
        return run_dir, state
    except Exception as exc:
        state.status = RunStatus.FAILED_EXECUTION
        state.error = f"{type(exc).__name__}: {exc}"
        for stage, status in list(state.stages.items()):
            if status == "RUNNING":
                state.stages[stage] = "FAILED"
        state.save(run_dir / "state.json")
        return run_dir, state


def status_from_validation(summary: ValidationSummary) -> RunStatus:
    if not summary.physics_passed:
        return RunStatus.FAILED_PHYSICS_GATE
    if not summary.regression_available:
        return RunStatus.PHYSICS_VALID_NO_REFERENCE
    if not summary.regression_passed:
        return RunStatus.PHYSICS_VALID_BUT_REGRESSION_DRIFT
    return RunStatus.ACCEPTED


def _write_validation_json(run_dir: Path, summary: ValidationSummary) -> None:
    payload = {
        "schema_version": "1.0",
        "metrics": summary.metrics.to_dict(),
        "physics_passed": summary.physics_passed,
        "regression_passed": summary.regression_passed,
        "regression_available": summary.regression_available,
        "physics_gates": [gate.__dict__ for gate in summary.physics_gates],
        "regression_gates": [gate.__dict__ for gate in summary.regression_gates],
    }
    (run_dir / "validation.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def write_reference_validation(
    config: WorkflowConfig,
    output: Path,
) -> ValidationSummary:
    summary = validate_frozen_reference(config)
    payload = {
        "schema_version": "1.0",
        "source": "frozen_phase38_reference",
        "metrics": summary.metrics.to_dict(),
        "physics_passed": summary.physics_passed,
        "regression_passed": summary.regression_passed,
        "physics_gates": [gate.__dict__ for gate in summary.physics_gates],
        "regression_gates": [gate.__dict__ for gate in summary.regression_gates],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary
