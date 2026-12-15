# P1 作业3验收记录

- 日期：2026-11-27
- 分支：`codex/p1-assignment3`
- 实现提交：`358d528`
- 目标：完成架构 Agent、Design Spec 交接、任务图版本锁定、执行控制和主仓联调。

## 验证命令

```powershell
D:\Anaconda\python.exe -m pytest -q
D:\Anaconda\python.exe -m orchestrator.assignment3_demo
D:\Anaconda\python.exe -m orchestrator.demo
```

## 实测结果

- 全量测试：`136 passed`
- 作业3全链路：`COMPLETED`
- Design Spec：`CONFIRMED`，P2 PM 已签收
- 运行版本：模板 `TPL-SE-WORKFLOW@3.0`、规格 `DS-PRD-CODE-REVIEW@1.0-r1`、任务图 `G-DS-PRD-CODE-REVIEW@1.0`
- 暂停期间派发任务数：`0`
- P3 门禁：5 个任务全部 `PASS`
- 节点尝试：`5`
- 运行产物引用：`5`
- 错误依赖试运行：被 `TASK_GRAPH_INVALID` 拦截
- 旧运行重开依赖：仍为原始 `T-04`
- 原烟雾演示：两轮 DAG，3 个节点尝试，8 条事件，3 个产物

## 验收映射

| 验收项 | 结果 |
| --- | --- |
| 新增评审依赖阻塞下游 | 通过 |
| 编辑工作流后旧运行开原图与产物引用 | 通过 |
| 错误依赖阻止执行，修复后可试运行与锁版 | 通过 |
| 暂停不派发，继续后恢复 | 通过 |
| 独立任务并行波次 | 通过 |
| 条件跳过后汇合 | 通过 |
| 有限返工终止并转人工 | 通过 |
| 重试生成新尝试编号 | 通过 |
| 人工审批与检查点恢复可追溯 | 通过 |

## 说明

- 锁定的运行图、产物引用、事件和尝试记录均带共享标识，可回到同一运行。
- P5 可直接读取 `RunVersionSnapshot`、`ExecutionStepResult` 和事件中的状态、证据与操作结果。
- P6 可通过现有 `EventStore` / `RunStore` 注入持久化实现。
