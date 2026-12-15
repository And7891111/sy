> 历史留档文档（随 main 分支合并）：记录上一阶段的分工、过程与原型，不作为本次 Taskflow 项目的分工、运行或演示依据。本次分工以 P1~P6 为准，运行入口为 `npm run dev`。

# P1 架构与编排内核工作大纲

## 1. 目标与边界

P1 的目标是冻结编排内核的架构、数据契约、状态机、任务图和调度行为，让 P2、P4、P5、P6 能直接基于同一套字段和接口开发。

P1 不负责：

- P2 的规格解析、LLM 分解服务和提示词；
- P3 的质量门禁、评分与追踪矩阵；
- P4 的模拟沙箱、Git 模拟和工具注册；
- P5 的前端页面和实时界面；
- P6 的数据库、Express 接口、打包和最终汇报。

P1 必须在 Day1 交付可冻结的契约包。P1 延期会同时阻塞 P2 和 P5。

## 2. 目录放置规则

```text
docs/
  p1-architecture.md            # 项目级架构说明
  p1-presentation-notes.md      # 交给 P6 的一页汇报说明

wbs/
  p1-task-table.md              # P1 的 WBS 任务表
  dependency-matrix.md          # P1 输出与下游依赖

orchestrator/
  contracts/
    README.md                   # 契约包入口和版本
    data-contracts.md           # TaskGraph、TaskNode、Event、RunRecord 字段
    interface-contracts.md      # P1 对外 Python 接口
    error-codes.md              # P1 产生的错误码
    state-machine.md            # 五种状态与迁移规则
    task-graph.md               # 任务图字段、编号和校验规则
  core/
    __init__.py
    task_graph.py               # 图结构、编号和基础校验
    state_machine.py            # 状态迁移和合法性校验
    scheduler.py                # 调度和依赖顺序计算
    events.py                   # 事件定义与写入
    run_records.py              # 运行记录与节点运行记录
  tests/
    test_task_graph.py
    test_state_machine.py
    test_scheduler.py
    test_events.py
  p1-work-outline.md            # 本文件

engineering-log/
  decision-log.md               # P1 关键契约决策
  risk-register.md              # 阻塞下游的契约和排期风险
  contribution-log.md           # P1 每周交付与证据
  weekly/
    2026-11-20.md               # P1 本周工程进展
  reviews/
    p1-contract-review.md       # 契约评审记录
    p1-acceptance.md            # P1 最终验收证据
```

放置原则：

- 设计说明放 `docs/`，不把长篇说明塞进源码注释；
- 可执行源码只放 `orchestrator/core/`；
- 跨模块字段和接口文档放 `orchestrator/contracts/`；
- 作品验收、会议决定和责任证据放 `engineering-log/`；
- 任务分解和每周计划放 `wbs/`；
- 现有 `orchestrator/error_memory/` 属于异常与记忆模块，不要与 P1 内核源码混放。

## 3. 最终交付物

| 交付物 | 放置位置 | 验收方式 |
| --- | --- | --- |
| 架构设计说明 | `docs/p1-architecture.md` | P2、P4、P5、P6 能依据模块边界开发 |
| 数据结构契约 | `orchestrator/contracts/data-contracts.md` | 下游无需猜字段或改名 |
| 接口清单 | `orchestrator/contracts/interface-contracts.md` | 每个接口有输入、输出、异常和调用方 |
| 错误码清单 | `orchestrator/contracts/error-codes.md` | 与异常处理模块及 P6 接口层映射一致 |
| 状态机迁移表 | `orchestrator/contracts/state-machine.md` | 五种状态及其允许迁移可检查 |
| 任务图规范 | `orchestrator/contracts/task-graph.md` | 编号唯一、前置存在、依赖无环 |
| 状态机与调度器源码 | `orchestrator/core/` | 可通过样例独立运行 |
| 单元自测记录 | `orchestrator/tests/`、`engineering-log/reviews/p1-acceptance.md` | 测试命令和结果可复现 |
| P1 任务表 | `wbs/p1-task-table.md` | 每项工作有负责人、依赖、产物和期限 |
| 汇报说明 | `docs/p1-presentation-notes.md` | P6 可直接用于答辩 |

## 4. 契约包 Day1 必须冻结的内容

### 4.1 数据对象

- `TaskGraph`：任务集合、边集合、版本和图级元数据
- `TaskNode`：任务编号、标题、角色、依赖、状态、优先级和产物
- `StateTransition`：起点状态、终点状态、触发事件和约束
- `RuntimeEvent`：事件编号、类型、时间、任务引用和载荷
- `RunRecord`：一次运行的状态、开始时间、结束时间和结果
- `NodeRunRecord`：单任务尝试、耗时、结果和失败原因

### 4.2 Python 接口

契约至少定义以下调用边界：

```text
validate_task_graph(task_graph) -> ValidationResult
transition_task(task, event) -> TaskNode
schedule(task_graph) -> ScheduleResult
emit_event(run_id, event) -> RuntimeEvent
create_run_record(task_graph) -> RunRecord
```

实际函数签名、参数类型、返回结构和异常必须在 `interface-contracts.md` 中冻结。

### 4.3 状态机

- 状态总数固定为五种；
- 状态名称以课程说明书第 5.3 节为唯一来源；
- 不允许 P1、P3、P4 各自定义不同的状态名称；
- 非法迁移必须返回结构化错误；
- 状态迁移和事件写入必须在同一次调度事务中完成。

### 4.4 任务图规则

- 任务编号全局唯一；
- 每条依赖必须指向已存在的任务；
- 不允许任务依赖自身；
- 图中不允许循环依赖；
- 调度器只处理拓扑有序的任务；
- 空任务图必须能正常结束并返回空结果。

## 5. 一周执行安排

| 时间 | P1 工作 | 输出 |
| --- | --- | --- |
| Day1 上午 | 确认模块边界、数据流与下游接口 | 架构初稿、契约目录 |
| Day1 下午 | 冻结字段、状态、错误码与函数签名 | 契约包 v1.0 |
| Day2 | 实现任务图结构、编号与基础校验 | `task_graph.py` 和测试 |
| Day2 | 实现状态机和迁移规则 | `state_machine.py` 和测试 |
| Day3 | 实现调度器、事件流、运行记录 | `scheduler.py`、`events.py`、`run_records.py` |
| Day3 结束 | 独立运行空任务和最小依赖样例 | 自测记录 |
| Day4 | 待命：向 P2/P3 解释契约、评审门禁逻辑 | 答疑记录、评审意见 |
| Day5 | 待命：评审 P4 执行链路 | 执行链路复核意见 |
| Day6–7 | 修复缺陷、配合 P6 集成、准备汇报 | 修复提交、汇报说明 |

## 6. 交接关系

| P1 输出 | 接收方 | 交接条件 |
| --- | --- | --- |
| 契约包 | P2 | 字段、状态、错误码冻结并完成评审 |
| 契约包 | P5 | 能直接用模拟数据生成页面和任务图 |
| 调度接口、事件定义 | P4 | 调度和状态迁移样例通过 |
| 契约、源码、测试 | P6 | 能被接口层调用并进入端到端回归 |

## 7. 完成检查

- [ ] Day1 契约包已提交并通知 P2、P4、P5、P6
- [ ] P2、P5 确认无需修改字段即可使用
- [ ] 五种状态名称与说明书第 5.3 节一致
- [ ] 任务编号、前置存在和依赖无环均有测试
- [ ] 调度器可以独立运行空任务样例
- [ ] 事件流和运行记录字段与契约一致
- [ ] 单元测试全部通过并记录命令与结果
- [ ] 已向 P2、P3、P4 解释接口并保留答疑记录
- [ ] 已向 P6 提供一页汇报说明和主链路数据流
- [ ] 所有交付物有唯一负责人、版本和验收证据
