# Taskflow 项目骨架与协作说明
版本：v2（已合并 main 分支 · 含 P1 契约包）
负责人：P6（骨架底座）

> **项目主线是 Python**：其中 **P1 编排内核**（架构 Agent/Design Spec 交接/版本锁定/条件与执行控制/任务图/状态机/调度/事件/运行记录）、**P2 分解服务**（规格模板/分解器/三项校验/模型网关）、**P3 质量门禁**（计划评审/产物复核）、**P4 沙箱执行**（执行器/重试转人工/真实产物生成）和 **P5 前端与报告**（七页控制台/SVG/Mermaid/运行报告）均已完成。P5 real 模式仍需与 P6 路由联调。
> **Node.js 骨架是 P6 附加的基础设施脚手架**：可运行的服务、数据库、路由壳、前端占位、测试与 CI，供需要时移植，**不是项目主线**。
>
> 两者关系：Python 是"项目实施主体（P1-P5 已完成）"，Node 骨架是"附加底座（可选移植）"。各 P 的正式交付物是 Python 代码与文档。

## 1. 启动方式

Python 主体（项目主线；P1-P5 已完成）：
- 编排器入口：`python -m orchestrator.demo`（P1 引擎 + P4 沙箱执行，可跑；产物输出到 `artifacts/`，已被 gitignore）
- 契约与说明：`orchestrator/contracts/`、`orchestrator/README.md`
- 测试：在仓库根目录运行 `python -m pytest -q`（当前实测 **136 passed**；以实际输出为准）
- 这是答辩和演示的主体（可演示 P1 引擎统计 + P4 真实产物落盘）

Node 骨架（P6 附加脚手架，可选）：
1. 安装依赖：`npm install`
2. 开发启动：`npm run dev`
3. 访问地址：http://localhost:3000
4. 健康检查：GET `/api/health`
5. 运行测试：`npm test`（CI 在 push/PR 到 `taskflow`/`main` 时自动运行）

> 两套内容语言不同、定位不同：Python 是项目实施主体，Node 是附加底座。Node 服务不依赖 Python，Python 也不需要启动 Node。

> ⚠️ **分工口径**：本项目分工一律以 P1（编排内核）、P2（分解 Agent）、P3（评审打分）、P4（沙箱执行）、P5（前端）、P6（骨架底座）为准。
> `docs/team-roles.md` 与 `engineering-log/`、`wbs/` 中的人员编号/姓名是上一阶段的历史留档，不作为本次分工依据。

## 2. 项目要求（必须遵守）

1. **接口统一前缀 `/api`**，路由文件放 `src/routes/`，在 `app.js` 中挂载。
2. **数据库只用 `src/db/connection.js` 导出的实例**，不要另建连接。
3. **业务字段以契约为准**：表结构变更必须先改 `docs/contract_v1.md` 引用的契约，再改 `src/db/schema.sql`。
4. **不可变快照语义**：对外返回的运行记录/节点记录不可被调用方修改（对齐 `orchestrator/contracts/data-contracts.md`）。
5. **测试配套**：每个模块写自己的 `tests/*.test.js`，CI 会自动跑；不要提交 `data/*.db`。
6. **原有团队文档保持原位**：`orchestrator/`、`wbs/`、`engineering-log/` 的文件不要移动，避免 import 路径与文档链接失效。

## 3. 目录说明与文件放置位置

### Node 骨架（P6 附加底座；业务 service 仅可选移植）

| 目录 | 用途 | 谁维护 |
| --- | --- | --- |
| `app.js` | 服务入口，挂载路由与静态资源 | P6 |
| `src/db/` | 连接、建表 SQL、初始化 | P6 底座；字段按契约调整（为可选移植准备） |
| `src/routes/` | 接口路由壳，前缀 `/api` | P6 底座；移植时各 P 写自己模块路由 |
| `src/services/` | 业务逻辑层 | 仅可选移植时各 P 填充；默认空壳 |
| `src/middleware/` | 中间件预留 | 按需 |
| `frontend/` | P5 七页可视化控制台、mock 数据、SVG/Mermaid 视图 | P5；P6 负责后续 real 接口联调 |
| `tests/` | 测试（node:test） | P6 底座 + 移植时各 P 补测试 |
| `data/` | sqlite 数据库文件，不提交 git | 运行时自动生成 |
| `.github/workflows/` | CI 工作流 | P6 |

### Python 主体文件（项目主线，保持原位）

这些是团队的交付物。P1-P5 均有真实代码与文档；P6 是附加骨架，但其业务路由仍需完成与 P5 real 模式的联调。

| 目录 | 用途 | 负责角色 | 类型/状态 |
| --- | --- | --- | --- |
| `orchestrator/contracts/` | 契约包（架构/数据/接口/状态机/任务图/错误码） | P1 编排内核 | ✅ 文档完成 |
| `orchestrator/core/` | 编排器核心实现（版本快照/执行控制/任务图/状态机/调度/事件/运行记录） | P1 编排内核 | ✅ **代码完成** |
| `orchestrator/decomposer/` | P2 分解服务（规格模板/分解器/三项校验/模型网关/样例集/测试） | P2 分解 Agent | ✅ **代码完成** |
| `orchestrator/sandbox/` | P4 沙箱执行（执行器/重试转人工策略/LLM 产物处理器/测试） | P4 沙箱执行 | ✅ **代码完成** |
| `orchestrator/error_memory/` | 异常处理与记忆模块 | 异常处理角色 | ✅ **代码完成** |
| `orchestrator/tests/` | P1/P3/P4 单元及集成测试 | P1、P3、P4 | ✅ 测试完成 |
| `orchestrator/agent-policy.md` | 智能体异常处置策略 | 异常处理角色 | ✅ 文档完成 |
| `wbs/` | WBS 任务表、依赖矩阵 | WBS 角色 | ✅ 文档完成（非 P2 实现代码） |
| `engineering-log/` | 决策、风险、贡献、周报、评审 | 全员 | ✅ 文档完成 |
| `docs/`（架构/分工/可视化） | 架构说明、汇报材料、可视化 | P1/P6 | ✅ 文档完成 |

> 真实代码有 `orchestrator/core/`、`orchestrator/decomposer/`、`orchestrator/quality/`、`orchestrator/sandbox/`、`orchestrator/report/`、`frontend/` 和 `orchestrator/error_memory/`。`team-roles.md` 里的人员编号是上一阶段分工留档。

## 4. 每人文件放置位置（P1~P6 职责与交付物）

角色按 P1~P6 描述职责。**目前 P1-P5 均有真实代码交付；P6 骨架已完成，但真实业务接口联调仍未完成**。

| 角色 | 职责 | Python 主体交付物现状 | Node 骨架（P6 附加，可选移植） |
| --- | --- | --- | --- |
| **P1 编排内核** | 架构 Agent、Design Spec 交接、版本快照、执行控制、任务图、状态机、调度、事件、运行记录 | ✅ 已实现：`orchestrator/architecture/`、`orchestrator/core/*.py`、`orchestrator/contracts/`、`orchestrator/tests/` | 如需移植：`src/services/*.js`（非必须） |
| **P2 分解 Agent** | 需求分解为 DAG | ✅ **已实现**：`orchestrator/decomposer/`（规格模板与提示词、分解器、三项校验、模型网关、样例集、24 项测试） | 如需移植：`src/services/decompose.js`（非必须） |
| **P3 评审打分** | 计划评审、产物复核、质量门禁 | ✅ 已实现：`orchestrator/quality/{gate,review}.py`、`docs/p3-quality-gate.md` | 如需移植：`src/services/review.js`（非必须） |
| **P4 沙箱执行** | 节点执行、重试、转人工 | ✅ **已实现**：`orchestrator/sandbox/`（执行器驱动尝试循环、L01/L02 重试/转人工、LLM 产物处理器、21 项测试；无密钥自动 mock） | 如需移植：`src/services/sandbox.js`（非必须） |
| **P5 前端** | 页面、状态展示、报告 | ✅ 已实现：七页控制台、SVG DAG、Mermaid、日志、质量追踪、运行报告；当前默认 mock 数据 | `frontend/`；real 模式待 P6 路由联调 |
| **P6 骨架底座** | 附加脚手架、整合留档 | ✅ 文档完成：`engineering-log/`、整合材料 | `app.js`、`src/db/`、`src/routes/`、`tests/`、`.github/workflows/` |

> 注：`docs/team-roles.md` 记录的是上一阶段的成员分工（1~6 号），与 P1~P6 角色划分不同，仅作历史留档。

## 5. 契约包与骨架对齐（关键）

**契约包位置**：`orchestrator/contracts/`（6 个文件）
- `data-contracts.md`：TaskNode、TaskGraph、RunRecord、NodeRunRecord、RuntimeEvent、ValidationResult、ReviewSession、持久化接口
- `interface-contracts.md`：validate_task_graph、topological_order、schedule、transition_task、run_task_graph、journal、recorder、正式 review 回调
- `state-machine.md`：六状态主链 + FAILED/PAUSED/CANCELLED + 迁移表
- `task-graph.md`：无环、拓扑序、优先级规则、稳定顺序
- `error-codes.md`：错误码
- `README.md`：契约索引

**Python 主体与契约的关系**：
- P1 的 Python 实现（`orchestrator/core/*.py`）已完整实现契约（`orchestrator/contracts/`），这是项目正式交付物
- Node 骨架的 `src/db/schema.sql` 字段按契约补充，仅为"如果要移植到 Node"时提供便利，**不要求移植**
- 目前 `src/services/` 仅有 `llm-adapter.js` 空壳、`app.js` 业务路由仍注释——这是 P6 附加底座的占位状态，不影响 Python 主体
- 详细字段映射见 `docs/contract_v1.md`（同样服务于"可选移植"）

**状态机（P1 定稿，不得自行发明）**：
```
PLANNED → WAITING → READY → RUNNING → REVIEW → COMPLETED
控制结果：FAILED（可 RETRY）、PAUSED（可 RESUME）、CANCELLED（终态）
终态 COMPLETED / CANCELLED 不接受后续迁移
```

## 6. 当前数据库表清单

`requirement`、`dag_graph`、`node_run`、`review_record`、`score_record`、`runtime_event`
（共 6 张，属 **Node 附加骨架**；字段按 `docs/contract_v1.md` → `orchestrator/contracts/data-contracts.md` 对齐。Python 主体的数据在 `orchestrator` 内存结构中，二者独立。）

## 7. 交付物现状清单（实测核对，区分"已实现"与"待实现"）

> 本节经实际运行核对：`python -m orchestrator.demo` 与 `python -m orchestrator.assignment3_demo` 可跑；`python -m pytest -q`（仓库根目录裸命令全量）实测 **136 passed**。P5 页面、报告和交互代码已落地，默认使用 mock 数据。

### 7.0 各角色完成度（实地核查，避免误解）

| 角色 | 职责 | 实际交付 | 状态 |
| --- | --- | --- | --- |
| **P1 编排内核** | 架构交接/版本锁定/执行控制/任务图/状态机/调度/事件/运行记录 | `orchestrator/architecture/`、`orchestrator/core/*.py`、`orchestrator/contracts/` + 测试 | ✅ **真实完成** |
| **异常记忆**（历史 5 号角色） | 异常快照与记忆 | `orchestrator/error_memory/*.py` + 测试 | ✅ **真实完成** |
| **P2 分解 Agent** | 需求拆解为 DAG | ✅ **真实完成**：`orchestrator/decomposer/`（规格模板与提示词、分解器、三项校验、模型网关、样例集、24 项测试全过） | 如需移植：`src/services/decompose.js`（非必须） |
| **P3 评审打分** | 计划评审、产物复核、质量门禁 | `orchestrator/quality/{gate,review}.py` + `orchestrator/tests/test_quality_gate.py`（路径已修复） | ✅ **真实完成** |
| **P4 沙箱执行** | 真实执行节点 | `orchestrator/sandbox/`（执行器 + 重试/转人工 + LLM 产物处理器 + 21 项测试） | ✅ **真实完成** |
| **P5 前端** | 页面、展示、报告 | `frontend/` 七页前端、SVG/Mermaid、日志与追踪；`orchestrator/report/` 报告模块 | ✅ **已实现（mock 数据）；real 模式待 P6 联调** |
| **P6 骨架底座** | 附加脚手架 | `app.js`、`src/db/`、`src/routes/`、`tests/`、`.github/` | ✅ 底座完成（非项目主线） |

### 7.1 已完成的内容（仅以下各项有真实产出）

| 交付物 | 位置 | 状态 |
| --- | --- | --- |
| 架构说明与汇报材料 | `docs/p1-architecture.md`、`orchestrator/README.md` | ✅ 文档完成（P1 产出） |
| WBS 任务表与依赖矩阵 | `wbs/` | ✅ 文档完成（WBS 角色产出） |
| 契约包（数据/接口/错误码/状态机/任务图） | `orchestrator/contracts/` | ✅ 文档完成（P1 产出） |
| 编排器核心源码（P1 引擎） | `orchestrator/core/*.py` | ✅ **代码完成** |
| 质量门禁模块（P3） | `orchestrator/quality/{gate,review}.py` | ✅ **代码完成**（计划评审/产物复核，路径已修复） |
| 异常记忆模块（异常处理角色） | `orchestrator/error_memory/*.py` | ✅ **代码完成** |
| 单元及集成测试（全量） | `orchestrator/**/tests/`、`orchestrator/tests/` | ✅ 测试完成（`python -m pytest -q` 实测 136 passed） |
| 决策/风险/贡献/周报/评审 | `engineering-log/` | ✅ 文档完成 |
| 沙箱执行模块（P4） | `orchestrator/sandbox/*.py` | ✅ **代码完成**（执行/重试/转人工/真实产物） |
| 演示入口 `python -m orchestrator.demo` | `orchestrator/demo.py` | ✅ 可运行，经 P4 沙箱执行并产出真实产物到 `artifacts/`（分类落盘） |

> 7.2 的任务 A/B/C 均已完成：Mermaid 流程图、运行报告和真实产物生成已接入 demo。

### 7.2 Python 输出层 —— 已实现

> 当前 demo 会生成代码、文档、测试产物，以及运行报告和 Mermaid 流程图。事件与运行记录默认仍在内存，P6 可通过 P1 的 `EventStore` / `RunStore` 接口接入持久化。

#### 任务 A：动态可视化流程图 —— **已完成**
- **目标**：运行时按实际 DAG 生成流程图，不是手工原型图
- **数据基础**：`TaskGraph.tasks`（`task_id`/`title`/`dependencies` 已完整）
- **要做**：
  1. P1 在 `orchestrator/core/task_graph.py` 加 `to_mermaid()` 方法，遍历任务与依赖边输出 mermaid 文本
  2. P5 新增 `orchestrator/report/flowchart.py`，调用该方法输出 `.md` 流程图文件到 `artifacts/`
  3. `demo.py` 加一行演示调用
- **验收**：运行 demo 能产出一张 mermaid 流程图（含任务节点 + 依赖箭头），可在 Markdown 预览器渲染
- **难度**：低（数据现成，纯本地格式化，半天可完成）

#### 任务 B：运行报告生成器 —— **已完成**
- **目标**：一次运行的事件+结果汇总成报告文件，不再只 print 统计 dict
- **数据基础**：`EventJournal.list_for_run()`（事件）、`RunRecorder` 的 `RunRecord`/`NodeRunRecord`（记录）
- **要做**：
  1. P5 新增 `orchestrator/report/run_report.py`，读 journal + recorder
  2. 生成结构化报告（运行状态、任务数、节点尝试、事件时间线），输出 Markdown/JSON 到 `artifacts/reports/`
  3. `demo.py` 调用并打印报告路径
- **验收**：运行 demo 能在 `artifacts/reports/` 生成一份报告文件，含状态与事件时间线
- **难度**：低（数据现成，纯本地汇总）

#### 任务 C：真实产物生成 —— 负责人 **P4**（沙箱执行），P1 提供执行接口 —— ✅ **已完成**
- **目标**：任务节点真正产出代码/文档/测试文件，替换 demo 里的 `simulated` 模拟值
- **实现情况**（2026-11-21，P4 交付）：
  1. 新增 `orchestrator/sandbox/`：执行器 `SandboxExecutor` 驱动尝试循环（P1 状态机迁移 + RunRecorder 记录 + AttemptRecord 快照追加），重试/转人工按 `agent-policy.md` L01/L02（E01/E04 各最多 2 次尝试，E02/E03/E05/E07 直接转人工）
  2. `LLMHandler` 调用大模型生成内容并按 代码/文档/测试 分类写入 `artifacts/{code,docs,tests}/`；复用 P2 网关约定（`LLM_API_KEY`/`LLM_BASE_URL`/`LLM_MODEL`，无密钥自动 mock 模式，配置后自动走真实模型）
  3. 节点 result 记录真实产物路径，`demo.py` 已替换模拟执行
- **验收**：✅ 运行 demo 后 `artifacts/` 下出现真实生成的文件（docs/code/tests 分类），不再是 simulated 占位；全量回归 `python -m pytest -q` 实测 136 passed
- **备注**：真实模型联调需配置 `LLM_API_KEY` 等环境变量（不提交 git）

> 分工总结：**任务 A/B/C 均已完成**。demo 现在可同时展示多轮 DAG 调度、真实产物落盘、Mermaid 流程图和运行报告。

### 7.3 P6 附加脚手架（Node，可选，非项目主线）

| 内容 | 位置 | 状态 |
| --- | --- | --- |
| 服务入口与健康检查 | `app.js` | ✅ 底座已搭 |
| 6 张表与自动建表 | `src/db/`、`data/` | ✅ 底座已搭 |
| 路由壳与前端占位页 | `src/routes/`、`frontend/` | ✅ 底座已搭 |
| 测试框架与 CI | `tests/`、`.github/workflows/` | ✅ 底座已搭 |
| 大模型适配层空壳 | `src/services/llm-adapter.js` | ✅ 占位 |
| 各业务 service（编排/评审/沙箱等） | `src/services/*.js` | ⚪ 可选移植，未做 |

> 结论：Python 主线 **P1-P5** 已实现，全量测试为 **136 passed**；Node 骨架已具备，但 P5 real 模式仍需 P6 完成路由与持久化联调。

## 8. 冻结与可变说明

✅ 冻结（不要改）：文件夹结构、表名、外键关系、接口前缀 `/api`、`orchestrator/` 与原 main 文档的位置
⚠️ 可变（按契约推进）：表内部业务字段、`src/services/` 里的实现、前端页面、测试用例

## 9. 关键文档索引（先看这些）

| 文件 | 作用 |
| --- | --- |
| `docs/skeleton.md` | 本文件：项目要求、目录、每人文件位置、契约对齐 |
| `docs/project-flow.md` | 项目主流程图（Mermaid，对应"需求→分解→编排→执行→评审→交付"） |
| `docs/contract_v1.md` | 契约索引与字段映射（骨架 ↔ P1 契约） |
| `orchestrator/contracts/README.md` | P1 契约包入口 |
| `orchestrator/contracts/data-contracts.md` | 数据结构定义（数据库字段以此为准） |
| `orchestrator/contracts/interface-contracts.md` | 接口签名（services 实现以此为准） |
| `orchestrator/contracts/state-machine.md` | 状态机与迁移表 |
| `docs/p1-architecture.md` | 编排器模块边界与设计 |
| `docs/team-roles.md` | 上一阶段分工留档（历史文档，不作为本次依据） |
| `wbs/dependency-matrix.md` | 任务依赖关系（历史留档，仅参考） |
| `engineering-log/decision-log.md` | 历史决策留档 |
