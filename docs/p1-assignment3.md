# P1 架构 Agent、编排执行与主仓联调

## 1. 本阶段交付

作业3中的 P1 负责从已确认 PRD 到可执行运行的完整控制面：

```text
Confirmed PRD
  -> Architecture Agent
  -> Design Spec 评审 / 修订 / 确认
  -> P2 PM 签收
  -> P2 分层任务图
  -> 试运行 / 版本锁定
  -> P1 并行调度、评审门禁和条件分支
  -> P3 门禁结论
  -> P4 单任务或批量执行
  -> 暂停 / 继续 / 重试 / 审批 / 检查点恢复
  -> 事件、尝试和版本审计
```

本阶段新增代码：

| 范围 | 文件 |
| --- | --- |
| 架构 Agent 与设计模型 | `orchestrator/architecture/` |
| 不可变运行版本快照 | `orchestrator/core/versioning.py` |
| 执行控制 | `orchestrator/core/execution_control.py` |
| P2 条件字段映射 | `orchestrator/decomposer/decomposer.py` |
| 全链路演示 | `orchestrator/assignment3_demo.py` |
| 契约 | `orchestrator/contracts/architecture.md` 及现有契约更新 |
| 测试 | `orchestrator/tests/test_architecture_agent.py`、`test_execution_control.py`、`test_run_versions.py`、`test_assignment3_integration.py` |

## 2. 架构 Agent

### 输入与输出

P2 用 `ConfirmedPrd` 提供冻结后的需求基线。P1 不修改原始编号：

```python
from orchestrator.architecture import ConfirmedPrd, RequirementRef

prd = ConfirmedPrd(
    prd_id="PRD-001",
    version="1.0",
    title="代码审查工作台",
    requirements=(
        RequirementRef(
            requirement_id="REQ-001",
            title="提交审查任务",
            acceptance_ids=("AC-001-A", "AC-001-B"),
        ),
    ),
)
```

P1 输出的 `DesignSpec` 包含：

- 模块、职责、文件范围和模块依赖；
- 接口、所属模块和可执行契约；
- `requirement_id` / `acceptance_id` 到模块、接口和证据位置的映射；
- 设计版本、修订号和评审状态。

默认 `ArchitectureAgent` 是确定性的离线实现。需要真实大模型时，向
`ArchitectureAgent(design_hook=...)` 注入生成器；生成结果仍经过统一编号校验、
评审、确认和签收，不能绕过状态机。

### 生命周期

```text
DRAFT
  -> REVIEW
     -> REVIEW_APPROVED -> CONFIRMED -> HANDOFF -> ACKNOWLEDGED
     -> CHANGES_REQUESTED -> REVISE -> DRAFT（revision_no + 1）
```

未确认的设计不能交给 P2。P2 PM 必须通过
`ArchitectureDesignService.acknowledge()` 记录 `acknowledged_by` 和
`acknowledged_at`。

## 3. 任务图试运行与版本锁定

```python
from orchestrator.core.versioning import RunVersionStore

store = RunVersionStore()
trial = store.trial_run(graph)
snapshot = store.capture(
    run_id="R-001",
    template={"template_id": "TPL-SE", "version": "3.0"},
    design_spec={"spec_id": "DS-PRD-001", "version": "1.0-r1"},
    graph=graph,
)
```

规则：

- 错误依赖、环、未知任务编号会在试运行阶段被拦截。
- 锁定后不改写模板、规格和任务图版本。
- 工作流后续编辑只影响新运行；旧运行通过
  `store.open_graph(run_id)` 重新打开原始图和产物版本。
- P4 用 `store.bind_artifact()` 将 `node_id + attempt_no` 与产物地址绑定；
  `store.list_artifacts(run_id)` 重开同一运行的原始产物引用。
- 每次快照保存内容摘要，便于审计和防篡改比对。

## 4. 执行控制器

`ExecutionController` 是 P1 对 P3/P4/P5/P6 的稳定控制面：

```python
controller = ExecutionController(
    run_id="R-001",
    graph=locked_graph,
    execute=execute_one_task,
    batch_execute=execute_parallel_wave,
    review=review_with_p3_gate,
    snapshot=snapshot,
    skip_evaluator=lambda task, context: task.skip_condition == "feature.off",
    max_rework_per_task=2,
)
```

支持的编排行为：

- 同一波次的独立任务可由 `batch_execute` 并行交给 P4；
- `REVIEW` 未通过时下游任务保持等待；
- `skip_condition` 命中后任务进入 `SKIPPED`，汇合节点可以继续；
- 评审连续退回达到上限后停止并转人工；
- `pause()` 后不派发新节点，`resume()` 从当前前沿继续；
- `retry()` 只接受 `FAILED`，下一次尝试由 `RunRecorder` 生成新的
  `attempt_no`；
- `approve()` 记录人工批准、评论和证据引用；
- `checkpoint()` / `restore()` 保存并恢复任务图、控制状态和返工计数。

约束：

- `execute` / `review` 只能返回同一任务的新状态快照。
- 任务状态始终通过 `transition_task()` 迁移。
- P3 的讨论和共识只发生在 `REVIEW` 内部，最终只产生一次主链状态迁移。
- 事件记录包含 `run_id`、任务、时间、类型、状态、证据引用、操作者和结果。

## 5. 与各角色的接口

| 角色 | P1 交付的接口 | 下游用法 |
| --- | --- | --- |
| P2 | `ConfirmedPrd` 输入、Design Spec 交接、PM 签收 | 以 `design_version` 和验收映射生成 WBS |
| P3 | `review` 回调、`approve` 人工入口 | 门禁结论只映射为批准、退回或等待人工 |
| P4 | `execute` / `batch_execute` | 单任务或并行波次执行，返回同一任务快照 |
| P5 | `RunVersionSnapshot`、事件、状态、阻塞原因 | 展示图、版本、日志、尝试和证据 |
| P6 | `EventStore` / `RunStore`、控制动作结果 | 持久化和 HTTP/SSE 暴露 |

## 6. 验收映射

| 作业3验收 | 实现与证据 |
| --- | --- |
| 独立评审依赖实际阻塞开发 | `test_review_dependency_blocks_downstream_until_review_passes` |
| 编辑工作流后旧运行仍开原图 | `test_old_run_reopens_its_original_graph_after_workflow_edit` |
| 错误依赖阻止执行 | `test_invalid_dependency_blocks_start`、`test_invalid_graph_cannot_be_locked_or_trial_run` |
| 修复后试运行、锁版、执行 | `RunVersionStore.trial_run()` / `capture()`、全链路演示 |
| 暂停不派发，继续后恢复 | `test_pause_prevents_dispatch_and_resume_continues` |
| 并行任务支持 | `test_batch_execute_dispatches_independent_parallel_frontier` |
| 条件跳过后汇合 | `test_conditional_skip_unblocks_a_join` |
| 有限返工可终止 | `test_bounded_rework_stops_and_waits_for_human` |
| 重试产生新尝试编号 | `test_retry_creates_a_new_attempt_and_is_recorded` |
| 人工审批与检查点可追溯 | `test_checkpoint_restore_and_human_approval_are_traceable` |
| 设计保留需求和验收编号 | `test_design_spec_preserves_every_requirement_and_acceptance_id` |
| 评审、修订、确认、P2 签收 | `test_design_must_be_confirmed_before_pm_handoff_and_ack_is_recorded`、`test_revision_preserves_requirement_traceability_and_increments_version` |

## 7. 演示

```powershell
D:\Anaconda\python.exe -m pytest -q
D:\Anaconda\python.exe -m orchestrator.assignment3_demo
D:\Anaconda\python.exe -m orchestrator.demo
```

`assignment3_demo` 会展示：

- PRD -> Design Spec -> 评审 -> 确认 -> P2 签收；
- P2 生成任务图；
- 模板、规格和图版本锁定；
- 暂停时派发数为 0；
- P3 门禁全部放行并完成运行；
- 修改图导致错误依赖被试运行拦截；
- 旧运行仍返回原始依赖。

运行摘要会写到 `artifacts/reports/p1-assignment3-summary.md`。
