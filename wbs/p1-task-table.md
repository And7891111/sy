> 历史留档文档（随 main 分支合并）：记录上一阶段的分工、过程与原型，不作为本次 Taskflow 项目的分工、运行或演示依据。本次分工以 P1~P6 为准，运行入口为 `npm run dev`。

# P1 任务分解

| 编号 | 工作项 | 交付物 | 依赖 | 验收 |
| --- | --- | --- | --- | --- |
| P1-01 | 冻结架构和模块边界 | `docs/p1-architecture.md` | 无 | P2/P4/P5/P6 能确定调用边界 |
| P1-02 | 冻结数据与接口契约 | `orchestrator/contracts/` | P1-01 | 下游无需猜字段 |
| P1-03 | 实现任务图与校验 | `orchestrator/core/task_graph.py`、测试 | P1-02 | 重复、未知、自依赖、环被拦截 |
| P1-04 | 实现状态机 | `orchestrator/core/state_machine.py`、测试 | P1-02 | 合法迁移通过，非法迁移结构化失败 |
| P1-05 | 实现调度器 | `orchestrator/core/scheduler.py`、测试 | P1-03、P1-04 | 优先级与依赖阻塞正确 |
| P1-06 | 实现事件流 | `orchestrator/core/events.py`、测试 | P1-02 | 并发下序号唯一且连续 |
| P1-07 | 实现运行记录 | `orchestrator/core/run_records.py`、测试 | P1-06 | 节点尝试可追溯且快照不变 |
| P1-08 | 冒烟与验收 | `orchestrator/demo.py`、验收记录 | P1-03～P1-07 | 最小链路可运行 |
| P1-09 | 下游答疑与复核 | 评审记录 | P1-02 后 | P2/P3/P4 问题有记录 |
| P1-10 | 实现完整 DAG 编排循环 | `orchestrator/core/orchestration_loop.py`、循环测试 | P1-03～P1-07 | 依赖波次重调度、审核/人工/停滞/轮数上限正确 |
| P1-11 | 提供 P5 Mermaid 导出能力 | `TaskGraph.to_mermaid()`、专项测试、P5 接入文档 | P1-03 | 输出稳定、可转义、非法图被拦截 |
| P1-12 | 增加评审事件类型 | `REVIEW_STARTED`、`REVIEW_OPINION`、`REVIEW_CONSENSUS` | P1-02 | 可回放 reviewer_id、opinion 和 consensus |
| P1-13 | 同步评审契约 | `data-contracts.md`、`interface-contracts.md` | P1-02 | P3/P5 使用同一字段 |
| P1-14 | 提供正式 review 回调示例 | `orchestration_loop.py` 文档、契约示例 | P1-04 | 讨论结束只产生一次状态迁移 |
| P1-15 | 修正文档口径 | `docs/skeleton.md`、`docs/project-flow.md` | P1-02 | 测试数、P4 数量、P5 状态与代码一致 |
| P1-16 | 增加仓库展示入口 | 根 `README.md` | P1-02 | 一条命令能启动演示 |
| P1-17 | 留出持久化接口 | `EventStore`、`RunStore` 及注入测试 | P1-06 | P6 可注入数据库实现，不传 store 保持内存模式 |
