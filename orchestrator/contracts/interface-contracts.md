> 契约依据文档（原 main 分支的 P1 契约）：定义本次项目的数据结构、接口、状态与错误码语义，Node 实现以其为准（语言为 Python 签名，仅表达语义）。落地映射见 `docs/contract_v1.md`，运行入口为 `npm run dev`。

# P1 接口契约

## 任务图

```python
validate_task_graph(task_graph: TaskGraph) -> ValidationResult
topological_order(task_graph: TaskGraph) -> tuple[str, ...]
require_valid_graph(task_graph: TaskGraph) -> tuple[str, ...]
TaskGraph.to_mermaid() -> str
```

- `validate_task_graph` 不抛业务异常，返回全部可发现问题。
- `topological_order` 对合法图返回稳定拓扑顺序；非法图抛 `TaskGraphInvalidError`。
- 空合法图返回空元组。
- `to_mermaid()` 返回纯 Mermaid 源码，不包含 Markdown 围栏。
- `to_mermaid()` 在导出前校验任务图；非法图抛 `TaskGraphInvalidError`。
- Mermaid 节点 ID 按任务顺序固定为 `N0`、`N1`、`N2`，标签包含任务编号、标题和状态。

## 状态机

```python
allowed_events(status: TaskStatus) -> tuple[TransitionEvent, ...]
transition_task(task: TaskNode, event: TransitionEvent) -> TaskNode
```

- 返回值是新任务快照，不原地修改输入。
- 非法迁移抛 `InvalidTransitionError`。

## 调度器

```python
schedule(task_graph: TaskGraph) -> ScheduleResult
```

`ScheduleResult`：

```text
ordered_task_ids: tuple[str, ...]
runnable_task_ids: tuple[str, ...]
blocked_reasons: dict[str, tuple[str, ...]]
```

- 非法图抛 `TaskGraphInvalidError`。
- `runnable_task_ids` 已按优先级和稳定顺序排序。
- `schedule()` 只计算当前快照，不维护跨轮执行状态，也不负责推进任务状态。

## 完整 DAG 编排循环

```python
run_task_graph(
    graph: TaskGraph,
    execute: Callable[[TaskNode], TaskNode],
    review: Callable[[TaskNode], TaskNode] | None = None,
    *,
    max_rounds: int = 100,
) -> LoopResult
```

- P1 负责把 `PLANNED` 转成 `WAITING`，并在依赖完成后把 `WAITING` 转成 `READY`。
- 每一轮调用一次 `schedule()`，执行本批可运行任务，再重新调度。
- `execute` 由 P4 适配：只能返回同一任务的新状态快照。
- P4 成功停在 `REVIEW`；`review` 由 P3 提供，决定 `COMPLETED` 或退回 `READY`。
- P3 未实现时，仅 demo 可以注入明确标记的自动审核器。
- 终止结果：`COMPLETED`、`WAITING_FOR_REVIEW`、`WAITING_FOR_HUMAN`、`BLOCKED`、`STALLED`、`MAX_ROUNDS`。
- 多 Agent 讨论只发生在 `REVIEW` 内部；讨论结束后 `review` 只能返回一次状态迁移。

## 正式 review 回调

`review` 不是 demo 桩。P3 应在回调内部完成多 Agent 会审、共识收敛和事件写入，
然后统一返回一次任务快照：

```python
from dataclasses import replace

from orchestrator.core.events import EventType
from orchestrator.core.state_machine import TransitionEvent, transition_task
from orchestrator.core.task_graph import TaskStatus


execution_results = {}


def execute_with_evidence(task):
    result = sandbox_executor.run_task(run_id, task)
    execution_results[task.task_id] = result
    return replace(task, status=TaskStatus(result.status))


def review_with_panel(task):
    session = review_panel.start(
        run_id=run_id,
        task=task,
        evidence=execution_results[task.task_id],
    )
    journal.emit(
        run_id,
        EventType.REVIEW_STARTED,
        task_id=task.task_id,
        payload={
            "session_id": session.session_id,
            "attempt_no": session.attempt_no,
            "reviewer_ids": list(session.reviewer_ids),
        },
    )

    for opinion in review_panel.collect_opinions(session):
        journal.emit(
            run_id,
            EventType.REVIEW_OPINION,
            task_id=task.task_id,
            payload={
                "session_id": session.session_id,
                "reviewer_id": opinion.reviewer_id,
                "opinion": opinion.opinion,
            },
        )

    consensus = review_panel.converge(session)
    journal.emit(
        run_id,
        EventType.REVIEW_CONSENSUS,
        task_id=task.task_id,
        payload={
            "session_id": session.session_id,
            "consensus": consensus.consensus,
        },
    )

    if consensus.consensus["decision"] == "APPROVE":
        return transition_task(task, TransitionEvent.APPROVE)
    if consensus.consensus["decision"] == "REQUEST_CHANGES":
        return transition_task(task, TransitionEvent.REQUEST_CHANGES)
    return task  # ESCALATE：保持 REVIEW，等待人工


loop_result = run_task_graph(
    graph,
    execute_with_evidence,
    review_with_panel,
)
```

约束：

- 三位评审者的独立意见先全部写入 `REVIEW_OPINION`，再由 P3 写入一次 `REVIEW_CONSENSUS`。
- 任一高危安全问题可按 P3 策略直接共识为 `ESCALATE`。
- `ESCALATE` 不迁移任务状态，任务保持 `REVIEW`。
- 最终只调用一次 `transition_task()`，不新增评审状态到六状态主链。

## 持久化接口

```python
EventJournal(store: EventStore | None = None)
RunRecorder(journal: EventJournal, store: RunStore | None = None)
```

P6 实现 `EventStore` 和 `RunStore` 后注入；不传 store 时保持原有纯内存行为。
事件先分配运行内序号，再同步追加到 store。运行记录在创建、节点开始/结束和
运行结束时提交不可变快照。

## 事件流

```python
journal.emit(run_id, event_type, task_id=None, payload=None) -> RuntimeEvent
journal.list_for_run(run_id) -> tuple[RuntimeEvent, ...]
```

## 运行记录

```python
recorder.start_run(run_id, graph_id, graph_version) -> RunRecord
recorder.start_node(run_id, task_id, input_snapshot) -> NodeRunRecord
recorder.finish_node(run_id, task_id, attempt_no, outcome, result=None, error=None) -> NodeRunRecord
recorder.finish_run(run_id, outcome) -> RunRecord
recorder.get_run(run_id) -> RunRecord
```

所有返回的 `RunRecord` 和 `NodeRunRecord` 为不可变快照。后续操作不会修改调用方已持有的对象。

## 架构 Agent 与 Design Spec

```python
ArchitectureDesignService.create_draft(prd) -> DesignSpec
ArchitectureDesignService.submit_for_review(design_id) -> DesignSpec
ArchitectureDesignService.review(
    design_id,
    decision=ArchitectureDecision.APPROVE | REQUEST_CHANGES,
    reviewer_id=...,
    comment=...,
) -> DesignSpec
ArchitectureDesignService.revise(design_id, feedback=...) -> DesignSpec
ArchitectureDesignService.confirm(design_id, operator=...) -> DesignSpec
ArchitectureDesignService.handoff(design_id) -> DesignHandoff
ArchitectureDesignService.acknowledge(
    handoff_id,
    pm_owner=...,
    comment=...,
) -> DesignHandoff
```

- 只有 `CONFIRMED` 的 Design Spec 可以交给 P2。
- PM 签收必须记录 `acknowledged_by` 与 `acknowledged_at`。
- 每次修订生成新的 `revision_no`，并完整保留原需求编号与验收编号。
- 默认 `ArchitectureAgent` 是确定性的无密钥实现；可通过 `design_hook` 注入模型生成器，评审、确认和签收语义不变。
- 详见 `architecture.md`。

## 版本快照

```python
RunVersionStore.trial_run(graph) -> TrialRunResult
RunVersionStore.capture(
    run_id=...,
    template=...,
    design_spec=...,
    graph=...,
) -> RunVersionSnapshot
RunVersionStore.get(run_id) -> RunVersionSnapshot
RunVersionStore.open_graph(run_id) -> TaskGraph
RunVersionStore.bind_artifact(run_id, node_id=..., attempt_no=..., reference=...) -> ArtifactRef
RunVersionStore.list_artifacts(run_id) -> tuple[ArtifactRef, ...]
```

- `trial_run()` 只校验和试调度，不锁定版本。
- `capture()` 校验图后一次性锁定模板、规格和图的编号、版本与内容摘要。
- 同一 `run_id` 不能重复绑定；旧运行的 `open_graph()` 永远返回当时的图。
- P4 完成一次尝试后通过 `bind_artifact()` 把产物地址绑定到同一运行；旧运行的产物引用不随工作流后续编辑变化。

## 执行控制

```python
controller = ExecutionController(
    run_id=...,
    graph=...,
    execute=...,
    review=...,
    batch_execute=...,
    skip_evaluator=...,
    max_rework_per_task=2,
)
controller.start()
controller.advance()
controller.pause(operator=..., reason=...)
controller.resume(operator=...)
controller.retry(task_id, operator=...)
controller.approve(task_id, operator=..., evidence_refs=...)
controller.checkpoint(operator=..., label=...)
controller.restore(checkpoint_id, operator=...)
```

- `execute` 保持 P4 单任务回调契约。
- `batch_execute(tasks)` 可一次接收同一波次的全部独立任务，用于 P4 并行执行；必须返回本批全部任务的状态快照。
- `skip_evaluator(task, context)` 只在任务前置已满足时调用，返回 `True` 表示条件分支未选中。
- 暂停时 `advance()` 不派发任何新节点；继续后从当前可运行前沿恢复。
- 评审持续退回时，达到 `max_rework_per_task` 即停止并转人工。
- 所有控制动作写入带 `operator`、`state`、`evidence_refs` 和 `operation_result` 的事件。
