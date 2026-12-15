> 历史留档文档（随 main 分支合并）：记录上一阶段的分工、过程与原型，不作为本次 Taskflow 项目的分工、运行或演示依据。本次分工以 P1~P6 为准，运行入口为 `npm run dev`。

# P1 贡献记录

| 日期 | 成员 | 交付物 | 证据 |
| --- | --- | --- | --- |
| 2026-11-20 | P1 | 任务图结构、校验与拓扑排序 | `orchestrator/core/task_graph.py`、6 项测试 |
| 2026-11-20 | P1 | 任务状态机 | `orchestrator/core/state_machine.py`、7 项测试 |
| 2026-11-20 | P1 | 调度器 | `orchestrator/core/scheduler.py`、5 项测试 |
| 2026-11-20 | P1 | 事件流与运行记录 | `events.py`、`run_records.py`、5 项测试 |
| 2026-11-20 | P1 | 最小链路烟雾流程 | `orchestrator/demo.py`、1 项测试 |
| 2026-11-22 | P1 | 完整 DAG 多轮调度循环 | `orchestrator/core/orchestration_loop.py`、6 项测试 |
| 2026-11-22 | P1 | P4 回调接入与依赖波次 demo | `orchestrator/demo.py`、3 个任务、2 轮调度 |
| 2026-11-22 | P1 | TaskGraph Mermaid 导出接口 | `TaskGraph.to_mermaid()`、5 项测试、P5 接入说明 |
| 2026-11-24 | P1 | 评审事件、评审会话契约、正式 review 回调 | `events.py`、`data-contracts.md`、`interface-contracts.md` |
| 2026-11-24 | P1 | P6 持久化接口与文档校正 | `EventStore`、`RunStore`、根 README、117 passed |
