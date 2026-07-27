from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from gui import services
from gui import jobs


st.set_page_config(page_title="RF腔热电耦合自动化仿真平台", layout="wide")
PAGES = ["首页", "COMSOL环境", "历史工况", "启动工况", "工况详情", "文件定位", "报告预览"]


def _status_label(status: str) -> str:
    if status == "ACCEPTED":
        return "🟢 内部基准通过"
    if status == "PHYSICS_VALID_NO_REFERENCE":
        return "🔵 计算完成｜物理检查通过｜无内部基准"
    if status in {"FAILED_PHYSICS_GATE", "FAILED_EXECUTION"}:
        return f"🔴 {status}"
    if status == "PHYSICS_VALID_BUT_REGRESSION_DRIFT":
        return f"🟠 {status}"
    return f"🔵 {status}"


def _gate_table(gates: list[dict] | None) -> list[dict]:
    return [
        {
            "gate": gate.get("name", services.UNAVAILABLE),
            "result": "PASS" if gate.get("passed") else "FAIL",
            "actual": gate.get("actual", services.UNAVAILABLE),
            "expected": gate.get("expected", services.UNAVAILABLE),
        }
        for gate in (gates or [])
    ]


def page_overview() -> None:
    st.title("RF腔热电耦合自动化仿真平台")
    st.warning("当前结果基于等效轴对称模型和等效换热边界，不代表真实设备工业签核。")
    counts = services.overview()
    columns = st.columns(3)
    columns[0].metric("正式工况", counts["formal_run_count"])
    columns[1].metric("内部基准通过", counts["accepted_count"])
    columns[2].metric("失败/回归漂移", counts["failed_count"])
    st.caption("本地只读控制台：不启动仿真、不写入运行证据、不验证许可证。")


def page_doctor() -> None:
    st.header("COMSOL环境检查")
    st.info("仅在点击后执行 comsolbatch.exe -version；不加载模型，不检查许可证。")
    if st.button("检查COMSOL环境", type="primary"):
        environment = services.check_comsol_environment()
        st.json(environment.to_dict())
        st.write(f"license_checked=false")
        st.write("model_solve_not_run=true")


def page_history() -> list[services.RunView]:
    st.header("历史工况")
    runs = services.formal_runs()
    statuses = sorted({run.status for run in runs})
    selected = st.multiselect("状态筛选", statuses, default=statuses)
    filtered = [run for run in runs if run.status in selected]
    st.dataframe(
        [
            {
                "run_id": run.run_id,
                "状态": _status_label(run.status),
                "创建时间": run.created_at,
                "P (W)": run.requested_power_w,
                "h (W/m²K)": run.requested_h_w_m2k,
                "最大温升 (K)": run.max_delta_temperature_k,
                "最大位移 (um)": run.max_displacement_um,
                "频偏 (kHz)": run.detuning_khz,
                "配置哈希": run.config_hash_short,
            }
            for run in filtered
        ],
        use_container_width=True,
        hide_index=True,
    )
    return filtered


def page_detail(run_id: str) -> None:
    st.header("工况详情")
    detail = services.run_detail(run_id)
    state = detail["state"]
    validation = detail["validation"]
    st.subheader(_status_label(str(state.status)))
    left, right = st.columns(2)
    with left:
        st.json({"workflow_mode": state.workflow_mode, "parameterization": state.parameterization, "stages": state.stages})
    with right:
        st.json({"metrics": state.metrics or services.UNAVAILABLE, "error": state.error or services.UNAVAILABLE})
    if validation is None:
        st.warning("验证结果不可用")
        return
    c1, c2 = st.columns(2)
    c1.write(f"物理门禁：{'通过' if validation.get('physics_passed') else '未通过/不可用'}")
    regression_label = (
        "无内部基准"
        if not validation.get("regression_available")
        else ("通过" if validation.get("regression_passed") else "未通过")
    )
    c2.write(f"历史回归门禁：{regression_label}")
    c1.dataframe(_gate_table(validation.get("physics_gates")), hide_index=True, use_container_width=True)
    c2.dataframe(_gate_table(validation.get("regression_gates")), hide_index=True, use_container_width=True)


def page_files(run_id: str) -> None:
    st.header("文件定位")
    payload = services.locate_evidence(run_id)
    entries = []
    for name, value in payload.items():
        if name in {"run_id", "diagnostic", "result_files"}:
            continue
        entries.append({"类别": name, "相对路径": value["relative_path"], "绝对路径": value["absolute_path"], "存在": value["exists"]})
    for value in payload["result_files"]:
        entries.append({"类别": f"result_files.{value['name']}", "相对路径": value["relative_path"], "绝对路径": value["absolute_path"], "存在": value["exists"]})
    st.dataframe(entries, hide_index=True, use_container_width=True)
    if any(not entry["存在"] for entry in entries):
        st.warning("存在缺失文件；这仅是定位结果，不改变工况状态。")


def page_report(run_id: str) -> None:
    st.header("报告预览")
    path, html = services.report_html_text(run_id)
    st.code(str(path), language=None)
    if html is None:
        st.warning("HTML报告不可用")
        return
    st.caption("安全文本预览：HTML不会作为脚本执行。")
    st.code(html[:20000], language="html")
    st.download_button("下载HTML报告副本", data=html, file_name=path.name, mime="text/html")


def legacy_main() -> None:
    page = st.sidebar.radio("页面", ["首页", "COMSOL环境", "历史工况", "工况详情", "文件定位", "报告预览"])
    if page == "首页":
        page_overview()
        return
    if page == "COMSOL环境":
        page_doctor()
        return
    runs = services.formal_runs()
    if page == "历史工况":
        page_history()
        return
    run_id = st.sidebar.selectbox("选择run_id", [run.run_id for run in runs])
    if page == "工况详情":
        page_detail(run_id)
    elif page == "文件定位":
        page_files(run_id)
    else:
        page_report(run_id)


def _open_existing_run(run_id: str, page: str) -> None:
    st.session_state["selected_run_id"] = run_id
    st.session_state["page"] = page


def page_launch() -> None:
    st.header("启动单个已有配置")
    st.warning("只能选择 configs/ 下的已有YAML配置。GUI不编辑参数、不提供force，并且一次只允许一个后台任务。")
    st.subheader("新建并计算工况")
    total_power_w = st.number_input("总损耗功率 P [W]", min_value=20.0, max_value=80.0, value=60.0, step=1.0)
    hconv_w_m2k = st.number_input("等效换热系数 h [W/(m²·K)]", min_value=1000.0, max_value=4000.0, value=3000.0, step=100.0)
    st.caption("仅接受当前M3参数契约范围：P=20–80 W，h=1000–4000 W/(m²·K)。GUI会生成独立配置，不修改既有配置。")
    new_environment_key = "new_parameter_environment"
    if st.button("检查新工况COMSOL启动条件"):
        st.session_state[new_environment_key] = services.check_launch_environment("configs/m3_baseline_40w_h2000.yaml")
    new_environment = st.session_state.get(new_environment_key)
    if new_environment is not None:
        st.json(new_environment.to_dict())
    else:
        st.info("尚未检查新工况COMSOL环境；不会自动探测。")
    new_confirmation = st.checkbox(
        f"我确认：将从GUI启动COMSOL，并创建不可覆盖的独立 {total_power_w:g} W / "
        f"h={hconv_w_m2k:g} W/(m²·K) 运行目录。",
        key="new_parameter_confirmation",
    )
    new_ready = bool(new_confirmation and new_environment is not None and new_environment.found and new_environment.bin_directory)
    if st.button("提交新工况", type="primary", disabled=not new_ready):
        try:
            new_job = services.submit_new_parameter_run(total_power_w, hconv_w_m2k, new_environment, new_confirmation)
        except jobs.AcceptedDuplicateJobError as exc:
            st.error(f"完全相同的已完成工况已存在：{exc.record.state.run_id}（{_status_label(str(exc.record.state.status))}）。禁止重复启动。")
        except jobs.GuiJobError as exc:
            st.error(str(exc))
        else:
            if new_job.get("status") == "FAILED":
                st.error(f"后台worker未能启动：{new_job.get('error_summary', services.UNAVAILABLE)}")
            else:
                st.success(f"已从GUI提交新工况job：{new_job['job_id']}。提交不等于计算通过；最终以 state.json 和物理门禁为准。")

    st.divider()
    st.subheader("选择已有配置")
    config_paths = services.launchable_configs()
    if not config_paths:
        st.error("configs/ 下没有可用YAML配置。")
        return
    selected = st.selectbox("选择配置", config_paths, key="launch_config")
    try:
        preflight = services.launch_preflight(selected)
    except jobs.GuiJobError as exc:
        st.error(str(exc))
        return
    config = preflight.config
    st.json(
        {
            "config_relative_path": preflight.config_relative_path,
            "workflow_mode": config.workflow_mode,
            "total_power_W": config.total_power_w,
            "convection_coefficient_W_m2K": config.hconv_w_m2k,
            "max_outer_iterations": config.parameters.max_outer_iterations,
            "config_hash": preflight.config_hash,
            "frozen_source_hashes": preflight.frozen_source_hashes,
        }
    )
    if preflight.accepted_duplicate is not None:
        run_id = preflight.accepted_duplicate.state.run_id
        st.success(f"已有完全相同的已完成工况：{run_id}（{_status_label(str(preflight.accepted_duplicate.state.status))}）。禁止再次启动。")
        columns = st.columns(3)
        columns[0].button("查看详情", on_click=_open_existing_run, args=(run_id, "工况详情"))
        columns[1].button("查看文件定位", on_click=_open_existing_run, args=(run_id, "文件定位"))
        columns[2].button("查看报告", on_click=_open_existing_run, args=(run_id, "报告预览"))
        return

    environment_key = f"launch_environment:{selected}"
    if st.button("检查COMSOL启动条件"):
        st.session_state[environment_key] = services.check_launch_environment(selected)
    environment = st.session_state.get(environment_key)
    if environment is None:
        st.info("尚未检查COMSOL环境；不会自动探测。")
    else:
        st.json(environment.to_dict())
    confirmation = st.checkbox("本操作将启动COMSOL并创建新的独立运行目录；不会覆盖已有工况。", key="launch_confirmation")
    can_submit = bool(confirmation and environment is not None and environment.found and environment.bin_directory)
    if st.button("提交单工况", type="primary", disabled=not can_submit):
        try:
            job = services.submit_single_run(selected, environment, confirmation)
        except jobs.GuiJobError as exc:
            st.error(str(exc))
        else:
            if job.get("status") == "FAILED":
                st.error(f"后台worker未能启动：{job.get('error_summary', services.UNAVAILABLE)}")
            else:
                st.success(f"已提交后台job：{job['job_id']}。已提交不等于已通过；最终以 state.json 和验证门禁为准。")

    st.subheader("后台任务状态")
    records = services.gui_jobs()
    if not records:
        st.caption("尚无GUI提交记录。")
        return
    st.dataframe(
        [
            {
                "job_id": job["job_id"],
                "status": job.get("status"),
                "config": job.get("config_relative_path"),
                "config_hash": str(job.get("config_hash", ""))[:12] or services.UNAVAILABLE,
                "COMSOL_version": job.get("discovered_comsol_version") or services.UNAVAILABLE,
                "submitted_at": job.get("submitted_at"),
                "PID": job.get("pid"),
                "run_id": job.get("created_run_id") or job.get("matched_run_id") or services.UNAVAILABLE,
                "final_run_state": services.gui_job_final_state(job) or services.UNAVAILABLE,
                "error": job.get("error_summary") or services.UNAVAILABLE,
            }
            for job in records
        ],
        hide_index=True,
        use_container_width=True,
    )
    st.caption("job状态仅记录提交/worker状态；物理结果以 runs/<run_id>/state.json 为准。")


def main() -> None:
    requested_page = st.query_params.get("page")
    if requested_page in PAGES:
        st.session_state["page"] = requested_page
    requested_run_id = st.query_params.get("run_id")
    if requested_run_id:
        st.session_state["selected_run_id"] = requested_run_id
    page = st.sidebar.radio(
        "页面",
        PAGES,
        key="page",
    )
    if page == "首页":
        page_overview()
        return
    if page == "COMSOL环境":
        page_doctor()
        return
    if page == "历史工况":
        page_history()
        return
    if page == "启动工况":
        page_launch()
        return
    runs = services.formal_runs()
    run_ids = [run.run_id for run in runs]
    if st.session_state.get("selected_run_id") not in run_ids:
        st.session_state.pop("selected_run_id", None)
    run_id = st.sidebar.selectbox("选择run_id", run_ids, key="selected_run_id")
    if page == "工况详情":
        page_detail(run_id)
    elif page == "文件定位":
        page_files(run_id)
    else:
        page_report(run_id)


if __name__ == "__main__":
    main()
