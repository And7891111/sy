# Taskflow 契约索引 v1（骨架 ↔ P1 契约）

> 权威契约在 `orchestrator/contracts/`，本文件只做**索引与字段映射**，不重复定义契约。
> 契约变更以 `orchestrator/contracts/` 为准，然后同步更新本文件与 `src/db/schema.sql`。

## 1. 契约包清单（权威来源）

契约文件的作者姓名见文件内原文（上一阶段留档）；本次项目按 P 角色对接，不再按人名认领。

| 文件 | 内容 | 本次对接角色 |
| --- | --- | --- |
| `orchestrator/contracts/README.md` | 契约包入口与总览 | P1 编排内核 |
| `orchestrator/contracts/data-contracts.md` | TaskNode / TaskGraph / RuntimeEvent / RunRecord / NodeRunRecord / ValidationResult | P1 编排内核 |
| `orchestrator/contracts/interface-contracts.md` | validate_task_graph / topological_order / schedule / transition_task / journal / recorder | P1 编排内核 |
| `orchestrator/contracts/state-machine.md` | 六状态主链 + 控制状态 + 迁移表 | P1 编排内核 |
| `orchestrator/contracts/task-graph.md` | 图校验规则与调度规则 | P1 编排内核 / P2 分解 Agent |
| `orchestrator/contracts/error-codes.md` | 错误码表与错误体格式 | P1 编排内核 |
| `docs/error_memory_contract.md` | 异常记忆契约 | P3 评审打分 / P4 沙箱执行 |
| `docs/p1-architecture.md` | 编排器模块边界 | P1 编排内核 |

## 2. 数据对象 → 数据库表字段映射

表名与外键已冻结（见 `src/db/schema.sql`），以下为**业务字段映射**。
注意：契约里的 `run_id` / `graph_id` 是业务字符串编号，数据库中用 `*_uid` 字段保存；数据库整数 `id` 仅作内部外键。

### dag_graph ← TaskGraph

| 契约字段（data-contracts.md） | 数据库字段 | 类型 | 说明 |
| --- | --- | --- | --- |
| `graph_id` | `graph_uid` | TEXT | 图稳定编号 |
| `version` | `version` | TEXT | 契约/图版本 |
| `tasks`（TaskNode[]） | `tasks_json` | TEXT | JSON 数组，元素结构见下 |
| （关联需求） | `req_id` | INTEGER FK | → requirement.id（冻结） |

TaskNode（存在 `tasks_json` 数组元素中）：`task_id`、`title`、`role`、`status`、`dependencies[]`、`priority`、`deliverable`

### node_run ← RunRecord + NodeRunRecord

| 契约字段 | 数据库字段 | 类型 | 说明 |
| --- | --- | --- | --- |
| `run_id` | `run_uid` | TEXT | 运行业务编号 |
| `graph_id` | `graph_uid` | TEXT | 所属图编号 |
| `graph_version` | `graph_version` | TEXT | 图版本 |
| `run status`（RunOutcome） | `run_status` | TEXT | RUNNING/COMPLETED/FAILED/CANCELLED |
| `task_id` | `task_uid` | TEXT | 任务编号 |
| `attempt_no` | `attempt_no` | INTEGER | 同任务内从 1 开始 |
| `input_snapshot` | `input_snapshot` | TEXT | JSON 对象 |
| `outcome`（NodeOutcome/null） | `outcome` | TEXT | 未结束为 NULL |
| `result` | `result_json` | TEXT | JSON 对象/null |
| `error` | `error_json` | TEXT | JSON 对象/null |
| `started_at` / `finished_at` | `started_at` / `finished_at` | TEXT | ISO 8601 UTC |
| （内部外键） | `dag_id` | INTEGER FK | → dag_graph.id（冻结） |

### RuntimeEvent（事件流）→ runtime_event 表

契约里的 `RuntimeEvent` 已落到第 6 张表 `runtime_event`（P1 Python 版存内存，Node 版预留持久化）：

| 契约字段 | 数据库字段 | 类型 | 说明 |
| --- | --- | --- | --- |
| `event_id` | `event_uid` | TEXT | 事件编号（`{run_id}-{sequence:06d}`） |
| `run_id`（业务字符串编号） | `run_uid` | TEXT | 运行业务编号 |
| （内部外键） | `run_id` | INTEGER FK | → node_run.id（冻结外键） |
| `sequence` | `sequence` | INTEGER | 运行内从 1 连续递增 |
| `event_type` | `event_type` | TEXT | 事件类型 |
| `timestamp` | `timestamp` | TEXT | ISO 8601 UTC |
| `task_id` | `task_uid` | TEXT | 关联任务，可空 |
| `payload` | `payload` | TEXT | JSON 对象 |

> 表已建好但为空（Node 骨架预留，Python 主体的事件在 `orchestrator/core/events.py` 内存中）；写入逻辑 `events.js` 仅在需要移植到 Node 时才实现，未实现不影响项目完成。

### review_record / score_record（P3）

契约未定义评审/评分对象；数据库物理字段已预留（`reviewer`/`decision`/`comment`、`dimension`/`score`/`comment`），业务语义由 P3 定义（不改表名与外键）。

## 3. 状态机 → status 字段取值

来源：`orchestrator/contracts/state-machine.md`

```
主链：PLANNED → WAITING → READY → RUNNING → REVIEW → COMPLETED
控制：FAILED（RETRY→READY）、PAUSED（RESUME→READY）、CANCELLED（终态）
终态 COMPLETED / CANCELLED 不接受后续迁移
```

两类状态字段分开，不要混用：
- **任务节点状态 `task.status`**（如 `dag_graph.tasks_json` 里的 `status`）：用上面六状态主链 + FAILED/PAUSED/CANCELLED，迁移规则由 `src/services/state-machine.js` 实现（P1）。
- **运行结果 `node_run.run_status`**：只用契约 `RunOutcome` 的四个值 `RUNNING/COMPLETED/FAILED/CANCELLED`，不放 PLANNED/WAITING 等中间态。
- **节点尝试结果 `node_run.outcome`**：用 `NodeOutcome`（成功/失败等），未结束为 NULL。

## 4. 错误码 → HTTP 响应

来源：`orchestrator/contracts/error-codes.md`

骨架统一错误体：

```json
{ "code": "INVALID_TASK_TRANSITION", "message": "任务 T-01 不能从 PLANNED 执行 APPROVE", "details": {} }
```

HTTP 语义按契约表：图校验失败 422、非法迁移/重复运行 409、运行不存在 404。

## 5. 契约接口的实现状态（P1 core 已完成）

契约接口（`orchestrator/contracts/interface-contracts.md`）列出的都是 **P1 编排内核**的函数，其 Python 实现在 `orchestrator/core/` 已完成（P2~P5 角色不在本契约接口范围内，其实现状态见 `docs/skeleton.md` 第 7 节）：

| 契约函数 | Python 实现（正式，已完成） | Node 可选移植落点（非必须） |
| --- | --- | --- |
| `validate_task_graph` / `require_valid_graph` | `orchestrator/core/task_graph.py` | `src/services/task-graph.js` |
| `topological_order` | `orchestrator/core/task_graph.py` | `src/services/task-graph.js` |
| `schedule` | `orchestrator/core/scheduler.py` | `src/services/scheduler.js` |
| `allowed_events` / `transition_task` | `orchestrator/core/state_machine.py` | `src/services/state-machine.js` |
| `journal.emit` / `journal.list_for_run` | `orchestrator/core/events.py` | `src/services/events.js` |
| `recorder.*` | `orchestrator/core/run_records.py` | `src/services/run-records.js` |

> Python 实现是项目正式交付物（实测 39 项测试全过）。Node 列仅为"若要移植到 P6 附加骨架"时的落点参考，**不是待办、不要求实现**。

## 6. 对齐状态

- [x] 契约包已并入仓库（`orchestrator/contracts/`）
- [x] Python 主体已实现契约（`orchestrator/core/*.py` + 实测 39 项测试全过）
- [x] Node 骨架 schema 字段已按契约补充（为可选移植提供便利）
- [x] `docs/skeleton.md` 已写明交付物清单与定位
- [x] RuntimeEvent 持久化表 `runtime_event` 已建（Node 骨架预留，非必须）
- ⚪ Node 版 services 移植：可选，未做不影响项目完成
