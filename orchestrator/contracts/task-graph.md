> 契约依据文档（原 main 分支的 P1 契约）：定义本次项目的数据结构、接口、状态与错误码语义，Node 实现以其为准（语言为 Python 签名，仅表达语义）。落地映射见 `docs/contract_v1.md`，运行入口为 `npm run dev`。

# 任务图契约

## 必填规则

1. `task_id` 非空且在图内唯一。
2. `title`、`role` 非空。
3. `dependencies` 只引用图内任务。
4. 任务不能依赖自身。
5. 图不能有循环依赖。
6. 空图合法。

## 调度规则

- `ordered_task_ids` 是稳定拓扑顺序。
- 只有 `READY` 任务可运行。
- `READY` 任务的所有依赖必须为 `COMPLETED`。
- `SKIPPED` 表示条件分支未选中；调度器将它和 `COMPLETED` 一样视为已满足的前置，从而允许汇合节点继续。
- 可运行任务按 `priority` 升序。
- 同优先级按拓扑稳定顺序。
- `blocked_reasons` 使用稳定机器码：
  - `STATUS_NOT_READY`
  - `DEPENDENCY_NOT_COMPLETED:<task_id>`

## 多轮循环

- 初始 `PLANNED` 任务由 P1 排队为 `WAITING`。
- 前置全部 `COMPLETED` 的 `WAITING` 任务升级为 `READY`。
- 每轮执行完当前 `runnable_task_ids` 后必须重新构造任务图并再次调度。
- `REVIEW` 不视为依赖已完成；必须由审核器推进到 `COMPLETED`。
- `TaskNode.skip_condition` 是可选机器条件键，不是 Python 表达式；实际真假由执行控制器的 `skip_evaluator` 决定。

## 编号建议

```text
P<人员>-<阶段>-<序号>
例如：P2-PLAN-001、P4-RUN-003
```

编号发布后不因标题修改而重排。
