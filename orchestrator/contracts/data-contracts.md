> 契约依据文档（原 main 分支的 P1 契约）：定义本次项目的数据结构、接口、状态与错误码语义，Node 实现以其为准（语言为 Python 签名，仅表达语义）。落地映射见 `docs/contract_v1.md`，运行入口为 `npm run dev`。

# P1 数据结构契约

## TaskNode

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `task_id` | string | 是 | 全局唯一稳定编号 |
| `title` | string | 是 | 任务标题 |
| `role` | string | 是 | 责任角色 |
| `status` | `TaskStatus` | 是 | 当前状态 |
| `dependencies` | string[] | 是 | 前置任务编号，默认空 |
| `priority` | int | 是 | 数值越小越优先，默认 100 |
| `deliverable` | string | 否 | 预期产物 |
| `skip_condition` | string | 否 | 条件分支键；为空表示无条件执行 |

## TaskGraph

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `graph_id` | string | 是 | 任务图稳定编号 |
| `version` | string | 是 | 契约/图版本 |
| `tasks` | `TaskNode[]` | 是 | 允许为空数组 |

## ValidationResult

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `valid` | bool | 是否通过 |
| `issues` | `ValidationIssue[]` | 结构化问题列表 |

## LoopRound / LoopResult

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `rounds` | `LoopRound[]` | 每一轮的可运行、已执行、已审核任务 |
| `terminal` | `LoopTerminal` | 循环终止原因 |
| `graph` | `TaskGraph` | 循环结束时的任务图快照 |
| `reason` | string | 终止原因的补充说明 |

`LoopRound` 包含 `round_no`、`runnable_task_ids`、`executed_task_ids`、`reviewed_task_ids` 和 `blocked_reasons`。

## RuntimeEvent

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `event_id` | string | `{run_id}-{sequence:06d}` |
| `run_id` | string | 所属运行 |
| `sequence` | int | 运行内从 1 开始连续递增 |
| `event_type` | `EventType` | 事件类型 |
| `timestamp` | ISO 8601 string | UTC 时间 |
| `task_id` | string/null | 关联任务 |
| `payload` | object | 事件附加数据 |
| `state` | string/null | 操作后的运行或任务状态 |
| `evidence_refs` | string[] | 产物、日志或测试证据引用 |
| `operator` | string/null | 人工或系统操作者 |
| `operation_result` | string/null | `SUCCESS`、`FAILED`、`WAITING_HUMAN` 等结果 |

评审过程使用以下事件类型，payload 必须保留可回放信息：

| 事件类型 | 必填 payload |
| --- | --- |
| `REVIEW_STARTED` | `session_id`、`reviewer_ids`、`attempt_no` |
| `REVIEW_OPINION` | `session_id`、`reviewer_id`、`opinion` |
| `REVIEW_CONSENSUS` | `session_id`、`consensus` |

## ReviewSession

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `session_id` | string | 单次评审会话编号 |
| `run_id` | string | 所属运行 |
| `task_id` | string | 被评审任务 |
| `attempt_no` | int | 被评审的节点尝试 |
| `status` | string | OPEN / DISCUSSING / CONSENSUS / DECIDED / ESCALATED |
| `opinions` | `ReviewOpinion[]` | 各评审者独立意见 |
| `consensus` | `ConsensusResult/null` | 收敛后的最终共识 |
| `started_at` | ISO 8601 string | 评审开始时间 |
| `ended_at` | ISO 8601 string/null | 评审结束时间 |

## ReviewOpinion

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `opinion_id` | string | 意见编号 |
| `session_id` | string | 所属评审会话 |
| `reviewer_id` | string | 评审者 ID，例如 security、logic、compliance |
| `opinion` | object | 结构化个人结论 |
| `opinion.decision` | string | PASS / REJECT / ABSTAIN |
| `opinion.severity` | string | INFO / MEDIUM / HIGH / CRITICAL |
| `opinion.reason` | string | 可读原因 |
| `confidence` | number | 0.0 到 1.0 |
| `evidence_refs` | string[] | 产物或日志位置 |
| `suggested_fix` | string | 建议修复 |
| `created_at` | ISO 8601 string | 意见时间 |

## ConsensusResult

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `consensus_id` | string | 共识编号 |
| `session_id` | string | 所属评审会话 |
| `consensus` | object | 共识结果 |
| `consensus.decision` | string | APPROVE / REQUEST_CHANGES / ESCALATE |
| `consensus.score` | number | 加权或平均评分 |
| `consensus.votes` | object | 各决策票数 |
| `consensus.dissent` | `ReviewOpinion[]` | 保留的少数意见 |
| `consensus.reason` | string | 共识形成说明 |
| `decided_at` | ISO 8601 string | 结论时间 |

## RunRecord

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `run_id` | string | 运行编号 |
| `graph_id` | string | 图编号 |
| `graph_version` | string | 图版本 |
| `status` | `RunOutcome` | RUNNING/COMPLETED/FAILED/CANCELLED |
| `created_at` | ISO 8601 string | 创建时间 |
| `template_id` | string/null | 锁定的编排模板编号 |
| `template_version` | string/null | 锁定的编排模板版本 |
| `spec_id` | string/null | 锁定的 Design Spec 编号 |
| `spec_version` | string/null | 锁定的 Design Spec 版本 |
| `finished_at` | ISO 8601 string/null | 结束时间 |
| `node_runs` | `NodeRunRecord[]` | 不可变节点尝试快照 |

## NodeRunRecord

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `run_id` | string | 所属运行 |
| `task_id` | string | 任务 |
| `attempt_no` | int | 同任务内从 1 开始 |
| `input_snapshot` | object | 启动时输入快照 |
| `started_at` | ISO 8601 string | 开始时间 |
| `outcome` | `NodeOutcome/null` | 未结束为 null |
| `finished_at` | ISO 8601 string/null | 结束时间 |
| `result` | object/null | 成功结果摘要 |
| `error` | object/null | 失败结构化原因 |

`NodeRunRecord.node_id` 是可读别名，值等于 `task_id`；审计落库优先使用
`run_id + node_id + attempt_no` 的联合定位。

## Architecture Design Spec

| 对象 | 关键字段 | 规则 |
| --- | --- | --- |
| `ConfirmedPrd` | `prd_id`、`version`、`requirements` | 来自 P2，需求编号和验收编号全局唯一 |
| `RequirementRef` | `requirement_id`、`acceptance_ids` | 设计阶段不得重编号 |
| `DesignModule` | `module_id`、`responsibility`、`file_scope`、`depends_on` | 每个模块必须有文件范围 |
| `DesignInterface` | `interface_id`、`module_id`、`contract` | 每个接口必须有可执行契约描述 |
| `AcceptanceMapping` | `requirement_id`、`acceptance_id`、`module_ids`、`interface_ids`、`evidence` | 每个验收编号恰好映射一次 |
| `DesignSpec` | `design_id`、`version`、`revision_no`、`status` | 对外不可变快照 |
| `DesignHandoff` | `design_version`、`requirement_ids`、`sent_at`、`acknowledged_by`、`acknowledged_at` | 未确认不得交接；P2 签收才完成交接 |

## RunVersionSnapshot

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `run_id` | string | 本次运行编号 |
| `template` | `VersionRef` | 模板编号、版本、内容摘要 |
| `design_spec` | `VersionRef` | 设计规格编号、版本、内容摘要 |
| `task_graph` | `VersionRef` | 图编号、版本、内容摘要 |
| `graph` | `TaskGraph` | 原始图深拷贝，供旧运行重开 |
| `created_at` | ISO 8601 string | 锁定时间 |

## ArtifactRef

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `run_id` | string | 所属运行 |
| `node_id` | string | 任务节点编号 |
| `attempt_no` | int | 产生该产物的尝试编号 |
| `reference` | string | 产物或隔离工作区地址 |
| `created_at` | ISO 8601 string | 绑定时间 |

## Persistence Contracts

P1 只定义持久化接口，具体 SQLite/数据库实现由 P6 完成。P1 内存在
`EventJournal` 和 `RunRecorder` 中保留镜像，传入 store 时同步写入。

```python
class EventStore(Protocol):
    def append_event(self, event: RuntimeEvent) -> None: ...
    def list_events(self, run_id: str) -> tuple[RuntimeEvent, ...]: ...

class RunStore(Protocol):
    def save_run(self, run: RunRecord) -> None: ...
    def save_node_run(self, run_id: str, node: NodeRunRecord) -> None: ...
    def get_run(self, run_id: str) -> RunRecord | None: ...
    def list_node_runs(self, run_id: str) -> tuple[NodeRunRecord, ...]: ...
```
