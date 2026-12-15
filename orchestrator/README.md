> 历史留档文档（随 main 分支合并）：记录上一阶段的分工、过程与原型，不作为本次 Taskflow 项目的分工、运行或演示依据。本次分工以 P1~P6 为准，运行入口为 `npm run dev`。

# P1 编排内核

## 使用

```python
from orchestrator.core import (
    TaskGraph,
    TaskNode,
    TaskStatus,
    schedule,
    run_task_graph,
    topological_order,
    validate_task_graph,
)
from orchestrator.architecture import ArchitectureDesignService, ConfirmedPrd
from orchestrator.core.execution_control import ExecutionController
from orchestrator.core.versioning import RunVersionStore
```

## 模块

- `core/task_graph.py`：图结构、校验、拓扑排序
- `TaskGraph.to_mermaid()`：稳定、可转义的 Mermaid 流程图源码
- `core/state_machine.py`：状态迁移
- `core/scheduler.py`：可运行任务选择
- `core/orchestration_loop.py`：完整 DAG 多轮调度、审核回调和终止判定
- `core/events.py`：线程安全事件日志
- `core/run_records.py`：运行与节点尝试快照
- `core/versioning.py`：模板、Design Spec 与任务图的不可变运行快照
- `core/execution_control.py`：并行波次、暂停/继续、重试、审批、条件跳过和检查点
- `architecture/`：架构 Agent、Design Spec 评审/修订/确认与 P2 签收
- `demo.py`：最小端到端烟雾流程
- `assignment3_demo.py`：PRD -> 架构设计 -> P2 -> P3 -> 版本锁定 -> 执行控制全链路

当前事件和运行记录存放于进程内存。持久化与 HTTP 暴露由 P6 负责，P1 只提供稳定接口。

评审讨论使用 `REVIEW_STARTED`、`REVIEW_OPINION`、`REVIEW_CONSENSUS`
三类事件，可回放每位评审者的 `reviewer_id`、`opinion` 和最终 `consensus`。
P6 可实现 `EventStore` / `RunStore` 并注入 `EventJournal`、`RunRecorder`，
不传 store 时保持原纯内存行为。

P4 继续负责单任务执行：返回 `REVIEW` 或 `FAILED` 的任务快照。P1 的 `run_task_graph()`
根据回调结果更新任务图并反复调用 `schedule()`。P3 审核完成前，依赖任务不会启动。

P5 的 Mermaid 接入步骤见 `docs/p5-mermaid-integration.md`。

P1 作业3的完整接口、验收映射和演示步骤见 `docs/p1-assignment3.md`。
