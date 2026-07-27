# RF 腔热电耦合自动化工作流

基于已有 COMSOL 射频腔电磁—热—结构模型的本地自动化工作流：提供参数化单工况配置、COMSOL 调用、分区式耦合求解、物理门禁、报告和历史证据管理。它不是通用 CAE 平台，也不构成真实设备、真实水路或工程签核。

中文操作说明见 [用户手册](用户手册.md)。开源边界见 [OPEN_SOURCE_BOUNDARY](docs/OPEN_SOURCE_BOUNDARY.md)。

## 功能范围

- CLI：配置检查、单工况运行、状态、报告、文件定位、环境 doctor、只读 campaign 规划和派生 SQLite 索引。
- 本地 Streamlit GUI：查看证据、定位文件、预览报告，并受控提交一个已有配置或一组 P/h 输入。
- 每个运行保存在独立目录；状态、验证门禁、日志和报告可追溯。
- `ACCEPTED` 仅表示物理门禁和内部历史回归均通过；无内部基准但物理通过的未知工况使用 `PHYSICS_VALID_NO_REFERENCE`。

## 五分钟启动

### 公开快照快速检查（无需 COMSOL、MPH 或 runs）

在本目录中执行：

```powershell
python -m pip install -e ".[gui,test]"
python -m pytest -q
python -m compileall -q .\src .\gui .\tests .\cae.py
python -m streamlit run .\gui\app.py --server.address 127.0.0.1
```

浏览器打开 <http://127.0.0.1:8501>。也可使用 `./Start-GUI.ps1 -Python <你的python解释器>`。GUI 只绑定本机，且首次页面加载不会检查许可证或求解模型。

### 接入本地模型后复现真实计算

公开 YAML 保留了模型与参考结果的相对位置接口，但 Git 快照不提供 MPH 和参考 CSV。补齐这些本地资产、COMSOL 和许可证后，才执行：

```powershell
python .\cae.py validate .\configs\baseline_40w.yaml
python .\cae.py check-reference .\configs\baseline_40w.yaml
```

在未补充 MPH 和参考 CSV 的纯净公开快照中，`validate` 返回 `INVALID` 是预期行为，不表示 Python 包或 GUI 安装失败。

## 架构

```text
GUI / CLI
    ↓
Python workflow（配置、身份哈希、任务锁）
    ↓
COMSOL adapter（可执行文件发现与批处理入口）
    ↓
RF → 热 → 结构外循环
    ↓
物理 / 回归门禁 → 独立运行目录、Markdown/HTML 报告、派生索引
```

详细说明见 [ARCHITECTURE](docs/ARCHITECTURE.md)。

## 常用命令

```powershell
python .\cae.py list
python .\cae.py status <run_id>
python .\cae.py report <run_id>
python .\cae.py locate <run_id> --json
python .\cae.py doctor --json
python .\cae.py campaign plan .\campaigns\phase38_verified_cases.yaml --output .\campaign_plans\phase38_verified_cases.json
```

`status`、`report` 和 `locate` 接受 `run_id` 或完整运行目录。`locate` 仅定位文件，不验证、打开、复制或修改证据。SQLite 索引是可从 `runs/` 重建的派生缓存，并非事实源。

## 状态与重复保护

| 状态 | 含义 |
| --- | --- |
| `ACCEPTED` | 物理门禁和内部历史回归均通过。 |
| `PHYSICS_VALID_NO_REFERENCE` | 计算完成、物理检查通过，但没有内部回归基准。 |
| `PHYSICS_VALID_BUT_REGRESSION_DRIFT` | 物理通过，但有基准且发生回归漂移。 |
| `FAILED_PHYSICS_GATE` | 数值或物理门禁失败。 |
| `FAILED_EXECUTION` | 预检、编译或求解执行失败。 |

在创建运行目录前，工作流比较完整配置哈希和冻结源哈希。`ACCEPTED` 与 `PHYSICS_VALID_NO_REFERENCE` 的完全相同工况均会被阻止，绝不覆盖旧证据；GUI 不提供 force 入口。

## 测试与无 COMSOL 环境

```powershell
python -m pytest -q
python -m compileall -q .\src .\gui .\tests .\cae.py
```

没有 COMSOL 或许可证时，仍可运行公开测试和使用 GUI 空证据界面；不能求解新模型。`check-reference` 属于完整本地证据库操作，要求使用者自备 MPH、原始参考 CSV 和正式运行证据，不属于干净公开快照的默认命令。`doctor` 只发现可执行文件并探测版本，`license_checked=false` 不代表许可证或模型求解能力已验证。

## 模型与许可证边界

COMSOL、RF Module、真实 MPH 模型和本机运行证据不随 Git 提供。使用者需自行安装并授权 COMSOL，并在本地配置自己的模型与环境。复现步骤和文件边界见 [REPRODUCTION](docs/REPRODUCTION.md) 与 [OPEN_SOURCE_BOUNDARY](docs/OPEN_SOURCE_BOUNDARY.md)。

## 当前冻结状态

技术功能已冻结；收口记录见 [PROJECT_CLOSEOUT](docs/PROJECT_CLOSEOUT.md)。
