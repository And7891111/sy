# P5 前端交互说明

> 适用版本：2026-12-01 同步。本文描述当前 `frontend/` 的真实交互、数据入口与限制。
> 主流程闭环：网页录入想法 → 确认规格 → 启动执行 → 失败节点原因 → 重试新增尝试 → 历史页按 `run_id` 回查同一次运行。
> 数据源：页面与状态层只经 `P5Adapter` 访问接口；`P5Flow` 负责本地任务/运行上下文，localStorage 仅作缓存与降级。

## 1. 目录与脚本

### 1.1 前端文件

```text
frontend/
├── index.html                 # 单 HTML、多 section 的页面骨架、顶部流程快捷导航、脚本引入
├── js/
│   ├── schema.js              # 契约字段清单、枚举、展示映射
│   ├── adapter.js             # mock/real 适配层、P6 路由表、SSE、写入降级
│   ├── flow.js                # 任务/想法/规格/运行/失败原因/重试/历史的状态层
│   ├── execution-view.js      # 执行页静态设计流程图与 Agent 职责面板
│   ├── render.js              # 项目、需求、规格、看板、DAG、日志、追踪、质量等渲染
│   ├── interact.js            # DAG 节点高亮、看板筛选、追踪跳转
│   ├── realtime.js            # 5 秒轮询刷新，real 模式自动开启
│   ├── workbench.js           # 评审编排、执行台、版本审计的契约样例展示
│   ├── backend-view.js        # 后端内容总览、real/mock 切换、token 输入
│   ├── template-view.js       # 编排工作台模板视图
│   └── mermaid-lite.js        # 本地 Mermaid 简化渲染器（无 CDN）
└── mock/data.js               # 按后端契约构造的 mock 数据
```

### 1.2 脚本加载顺序

`index.html` 底部按以下顺序加载，迁移入口时必须保留：

```html
<script src="js/mermaid-lite.js"></script>
<script src="js/schema.js"></script>
<script src="mock/data.js"></script>
<script src="js/adapter.js"></script>
<script src="js/flow.js"></script>
<script src="js/execution-view.js"></script>
<script src="js/render.js"></script>
<script src="js/interact.js"></script>
<script src="js/realtime.js"></script>
<script src="js/workbench.js"></script>
<script src="js/backend-view.js"></script>
<script src="js/template-view.js"></script>
```

其中 `mock/data.js` 提供 `P5Mock`；`adapter.js` 依赖 `P5Mock`；`flow.js`、`render.js`、`interact.js`、`realtime.js`、`backend-view.js` 依赖 `P5Adapter`。

### 1.3 页面

| 页面 | `data-page` | 主要用途 |
| --- | --- | --- |
| 新建任务 | `task-entry` | 创建任务上下文并进入需求录入 |
| 需求录入 | `requirement` | 录入想法，生成规格草案 |
| 规格确认 | `spec` | 冻结规格、启动执行 |
| 执行页面 | `execution` | 设计规格流程图与 Agent 职责 |
| 执行台 | `console` | 本次运行摘要、失败原因、重试、事件与产物 |
| 版本审计 | `audit` | 历史运行列表、按 `run_id` 回查同次运行流程 |
| 任务看板 | `board` | 历史任务（按 taskId 隔离） |
| 任务图 | `dag` | Mermaid + SVG DAG |
| 日志 | `logs` | 事件时间线 |
| 测试与追踪 | `trace` | 节点执行记录与错误详情 |
| 质量结果 | `quality` | 门禁、质量追踪矩阵、错误快照 |
| 评审编排 | `review` | 评审编排样例 |
| 项目 | `project` | 项目概览 |
| 后端内容 | `backend` | P6 接口总览、模式切换、token 配置 |
| 编排工作台 | `workbench` | 隐藏视图，模板视图入口 |

`requirement` 与 `workbench` 没有左侧导航按钮；`requirement` 通过新建任务、规格页“返回修改想法”或顶部流程快捷入口进入。顶部新增的“主流程”快捷导航包含：录入想法、确认规格、启动执行/失败重试、历史回查。

## 2. 启动与访问

### 2.1 P6 服务（推荐）

```bash
python -m p6 serve --port 3000
```

浏览器访问：`http://127.0.0.1:3000`。P6 同时提供静态前端与 `/api/*` 接口，适合 real 模式联调。

### 2.2 纯静态前端

```bash
cd frontend
python -m http.server 3000
```

浏览器访问：`http://localhost:3000`。该方式只适合 mock 演示；real 模式需要同源后端接口，否则请求会失败。

### 2.3 Node 骨架

```bash
npm install
npm start
```

`app.js` 仅挂载 `/api/health` 与静态目录；5 个业务路由仍未挂载，不建议作为 real 模式后端。

## 3. 模式、token 与接口

### 3.1 默认模式

`adapter.js` 默认 `mode = 'mock'`。浏览器控制台确认：

```js
P5Adapter.getMode()   // 'mock' 或 'real'
```

### 3.2 切换方式

方式 A：页面“后端内容”页点击“切换到 real 模式 / 切换到 mock 模式”。切换后会自动：

- 重拉后端运行列表；
- 刷新当前节点记录与运行详情；
- 重连 SSE 事件流；
- real 模式下自动开启 5 秒轮询。

方式 B：控制台临时切换：

```js
P5Adapter.setMode('real')
P5Adapter.getMode()
```

### 3.3 token

P6 启用 `P6_API_TOKEN` 时，除 health 外的接口需要 Bearer token 或 `?token=`。在“后端内容”页的“设置 token”输入框填写并保存，会调用：

```js
P5Adapter.setToken('your-token')
```

token 会由 `adapter.js` 自动附加到请求 query。未设置且后端要求鉴权时，real 请求会 401，UI 会显示本地降级提示。

### 3.4 适配层接口

读接口（P6 已有）：

- `getHealth()` `/api/health`
- `getRuns()` `/api/runs`
- `getRunDetail(runId)` `/api/runs/{run_id}`
- `getEventList()` `/api/events`
- `getTaskGraph()` `/api/task-graph`
- `getRunRecord()` `/api/run-record`
- `getNodeRecords()` `/api/node-records`
- `getMermaidSource()` `/api/mermaid-source`
- `getQualityResult()` `/api/quality-result`
- `getQualityTraceMatrix()` `/api/quality-trace-matrix`
- `getErrorSnapshot()` `/api/error-snapshot`
- `getArtifacts()` `/api/artifacts`
- `searchEvidence(q)` `/api/evidence/search`
- `getDoctor()` `/api/doctor`

写接口（前端已调用，P6 当前尚未提供）：

- `createIdea(payload)` → `/api/ideas`
- `confirmSpec(payload)` → `/api/specs/confirm`
- `startRun(payload)` → `/api/runs/start`
- `retryNode(taskId, payload)` → `/api/nodes/{task_id}/retry`
- `ingest(payload)` → `/api/runs/ingest`（P6 已有，但仅导入 P1 demo）
- `addIntervention(payload)` → `/api/interventions`（P6 已有）
- `addEvidence(payload)` → `/api/evidence`（P6 已有）

写接口统一经 `postJsonSafe` 包装：real 模式下后端返回 404/401 等错误时，不会阻断页面，而是返回 `{ ok:false, local:true, error }`，状态栏显示“后端暂不支持…，已本地降级”。

## 4. 主流程操作

### 4.1 新建任务

页面：`task-entry`。

1. 填写“任务名称”；
2. 选择“流程模板”；
3. 点击“创建任务并进入需求录入”。

`flow.js` 生成本地 `taskId`，状态为 `REQUIREMENT_INPUT`，并进入 `requirement` 页。

### 4.2 录入想法

页面：`requirement`。

1. 在 `#flow-idea` 输入想法；
2. 点击“提交想法并进入规格确认”。

行为：

- `flow.submitIdea()` 生成 `IDEA-*` 与规格草案 `SPEC-FLOW-*`；
- 经 `adapter.createIdea()` 提交；后端不支持时本地降级；
- 不再自动确认、不再自动启动执行；
- 跳转 `spec` 页。

### 4.3 确认规格

页面：`spec`。

1. 查看 `#flow-spec-confirm-preview` 中的规格草案；
2. 点击“确认规格并冻结”；
3. 确认后点击“启动执行”。

行为：

- `flow.confirmSpec()` 写入 `specConfirmed=true` 与 `confirmed_at`；
- 经 `adapter.confirmSpec()` 提交，后端不支持时本地降级；
- 未确认时点击“启动执行”会提示先确认规格。

### 4.4 启动执行

页面：`spec` → `console`。

点击“启动执行”后：

- `flow.startRun()` 构造本地运行 `R-FLOW-*`；
- 生成节点记录、失败节点、attempt 与事件；
- 经 `adapter.startRun()` 提交；
- 若后端返回 `run_id`，会整体替换本地运行号及其事件/尝试/节点记录；
- 跳转 `console` 页；
- real 模式下自动订阅当前运行的 SSE 事件流。

当前本地运行会固定构造一个失败节点 `P5-EXEC-001`，错误码 `AGENT_TIMEOUT`，用于演示失败原因与重试。

### 4.5 查看失败原因

页面：`console`。

在“本次运行（流程闭环）”卡片中：

- 点击“查看 `<task_id>` 失败原因”进入 `#flow-node-reason`；
- 详情展示运行编号、数据来源、错误码、错误说明以及该节点全部 attempt；
- 失败来源可能是本地运行记录，也可能是后端 `/api/node-records` 返回的结构化 `error`。

注意：执行页 `execution` 的静态流程图节点（`N1...N11`）点击后展示的是 Agent 职责，不展示失败原因。失败原因入口在执行台的按钮，或执行页的“查看失败原因 / 重试节点”快捷按钮。

### 4.6 重试并查看新增尝试

页面：`console`。

点击“重试失败节点”或失败原因卡片中的“重试该节点”：

- `flow.retryNode()` 计算 `attempt_no = 上次尝试 + 1`；
- 新增一条 attempt，`retry_of` 指向上一次尝试号；
- 保留原失败原因，便于回看第一次失败；
- 追加 `NODE_RETRIED` → `CHECKPOINT_RESTORED` → `NODE_FINISHED` 事件；
- 经 `adapter.retryNode()` 提交；后端不支持时本地降级；
- `#flow-node-reason` 与 `#flow-run-detail` 都能看到新增尝试。

### 4.7 历史回查

页面：`audit`。

“本次会话运行历史”合并两类运行：

- 本地会话运行（`localStorage` 中的 `R-FLOW-*`）；
- 后端 `/api/runs` 返回的运行列表（标注“后端运行列表”）。

点击“回查此运行”：

- `flow.refreshRunDetail(runId)` 在 real 模式调用 `/api/runs/{run_id}`；
- `#flow-run-detail` 展示同一运行的：
  - 运行元数据；
  - 节点记录与每次 attempt；
  - 事件时间线；
  - 产物引用；
  - 证据；
  - 人工干预；
  - 运行摘要。

本地运行也支持回查，详情中包含节点、尝试与事件时间线。

## 5. 状态层与持久化

`flow.js` 使用 localStorage key `p5-task-flow-state-v2`，保存：

- `tasks[]`：任务、想法、规格、确认状态、运行列表；
- `currentTaskId`；
- 每个运行中的 `node_runs`、`attempts`、`events`。

`flow.js` 还维护三类外部缓存：

- `externalNodeRecords`：来自 `adapter.getNodeRecords()`，用于失败原因与尝试合并；
- `externalRuns`：来自 `adapter.getRuns()`，用于历史列表；
- `externalRunDetail`：来自 `adapter.getRunDetail()`，用于同次运行聚合详情。

字段命名以 snake_case 为主；读取后端/样例时会兼容 `runId/run_id`、`specVersion/spec_version`、`startedAt/created_at` 等差异。

## 6. 实时刷新与 SSE

### 6.1 轮询

`realtime.js` 每 5 秒拉取：

- `taskGraph`
- `runRecord`
- `eventList`

数据签名不变时跳过重绘。real 模式自动开启；也可手动切换：

```js
P5Realtime.startRealtime()
P5Realtime.stopRealtime()
P5Realtime.toggleRealtime()
P5Realtime.isRunning()
```

当 `eventList` 发生变化时，会额外触发 `P5Flow.refreshNodeRecords()` 与 `P5Flow.refreshRunDetail()`。

### 6.2 SSE

`adapter.streamEvents()` 订阅 P6 的 19 种命名事件，例如 `RUN_STARTED`、`NODE_FINISHED`、`NODE_RETRIED`、`CHECKPOINT_RESTORED`、`RUN_COMPLETED` 等，同时保留默认 `message` 以接收 `connected` 帧。

`flow.reconnectEventStream()` 在以下时机重连：

- 启动执行；
- 切换任务；
- 后端运行号替换；
- real/mock 模式切换；
- 新建任务或重置时断开旧连接。

事件到达后会刷新节点记录；运行级事件与 `NODE_RETRIED` 还会刷新当前运行详情。

## 7. 数据映射

| 页面/功能 | 主要数据源 | 关键 DOM |
| --- | --- | --- |
| 新建任务 | `flow.createTask()` | `#flow-task-name`、`#flow-task-template` |
| 需求录入 | `flow.submitIdea()` + `adapter.createIdea()` | `#flow-idea`、`#flow-idea-status` |
| 规格确认 | `flow.confirmSpec()` + `adapter.confirmSpec()` | `#flow-spec-confirm-preview`、`#flow-spec-status` |
| 启动执行 | `flow.startRun()` + `adapter.startRun()` | `#flow-run-summary` |
| 失败原因 | 本地 `node_runs` + `adapter.getNodeRecords()` | `#flow-node-reason` |
| 重试 | `flow.retryNode()` + `adapter.retryNode()` | `#flow-node-reason`、`#flow-run-detail` |
| 历史回查 | `adapter.getRuns()` + `adapter.getRunDetail()` | `#flow-history`、`#flow-run-detail` |
| 后端内容 | `adapter.getHealth()` 等 | `#be-health`、`#be-mode` 等 |

## 8. 验证命令

```bash
node --test frontend/tests/p5-interaction.test.js
python -m pytest -q p6/tests/test_p6.py
python -m p6 verify
```

当前前端交互测试 16 项全部通过。真实联调可用：

```bash
python -m p6 serve --port 3000
```

然后在浏览器中切到 real 模式，历史页应能读到 P6 样例运行（如 `R-A3-DEMO`）的节点、事件、产物与证据。

## 9. 验收对照

| 验收点 | 当前状态 | 操作方式 |
| --- | --- | --- |
| 网页录入想法、确认规格并启动执行 | 前端闭环已实现；写接口缺失时本地降级 | `task-entry` → `requirement` → `spec` → `console` |
| 点失败节点看到原因 | 已实现，来源为本地运行记录/后端节点记录 | 执行台“查看失败原因” |
| 重试后看到新增尝试 | 已实现，`attempt_no` 递增、`retry_of` 关联、原错误保留 | 执行台“重试失败节点” |
| 历史页查回同一次运行流程 | 已实现，real 模式消费 `/api/runs/{run_id}` | 审计页“回查此运行” |
| SSE 事件实时刷新 | 已实现命名事件订阅与重连 | real 模式自动订阅 |
| token 配置 | 已实现 UI 入口 | 后端内容页“设置 token” |
| Mermaid 渲染 | 已实现，本地 `mermaid-lite.js`，无 CDN | 任务图页 |

## 10. 已知限制

1. P6 后端当前没有 `/api/ideas`、`/api/specs/confirm`、`/api/runs/start`、`/api/nodes/{task_id}/retry` 写入接口；真实模式下这些操作会返回本地降级提示。若要真实持久化，需要后端补接口。
2. P6 当前样例运行 `R-A3-DEMO` 全部节点成功、只有 attempt 1，没有失败/重试事件；失败原因与重试演示主要由前端本地运行提供。
3. 执行页静态流程图节点与真实运行 `task_id` 不对应，点击只展示 Agent 职责；失败原因入口在执行台。
4. `requirement`、`workbench` 是隐藏页面，无左侧导航按钮；通过顶部流程快捷入口或流程内按钮进入。
5. Node/Express 骨架 `app.js` 只挂载 health 与静态资源；5 个业务路由被注释，不建议作为 real 后端。
6. `workbench.js` 的评审编排/执行控制/版本审计展示仍包含契约样例数据；主闭环以 `flow.js` 与 `adapter.js` 为准。
7. Mermaid 使用本地简化渲染器，复杂 Mermaid 语法支持有限；SVG DAG 仍保留用于节点高亮与追踪跳转。

## 11. 相关脚本

- `orchestrator/report/flowchart.py`：将 `TaskGraph.to_mermaid()` 导出为 `artifacts/reports/flowchart.md`。
- `orchestrator/report/run_report.py`：生成运行报告 `artifacts/reports/report.md`。
- `p6/ingest.py`：把 P1 demo 结果导入 P6 SQLite，供 `/api/runs` 与 `/api/runs/{run_id}` 读取。

这些脚本与前端主流程相互独立；前端历史回查只依赖 P6 的读接口。
