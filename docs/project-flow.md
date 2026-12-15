# Taskflow 项目主流程图

> 本图描述项目端到端流程，角色为 P1~P6；Node 为 P6 附加骨架。
> 渲染方式：在支持 Mermaid 的 Markdown 预览器中打开本文件即可看到流程图。
> **重要**：图中 P1 编排、P2 分解、P3 质量门禁、P4 沙箱执行和 P5 前端/报告均已实现；P5 默认使用 mock 数据，real 模式仍需 P6 完成业务路由联调。"Node 落点"列仅为可选移植参考。
> 权威说明见 `docs/skeleton.md`，契约见 `docs/contract_v1.md` 与 `orchestrator/contracts/`。

## 主流程（对应参考图）

```mermaid
flowchart TD
    A["用户输入需求<br/>一句话 / 一段话 / 一份文档"] --> R["P2 需求讨论与 PRD 基线"]

    R --> S["P1 架构 Agent<br/>Design Spec 评审 / 确认 / PM 签收"]

    S --> B["P2 分解 Agent<br/>按任务图契约分解"]

    B -->|指定模型·强推理| C["产出<br/>结构化任务树 + 依赖图 + 验收标准"]

    C --> V["P1 试运行与版本锁定<br/>模板 / 规格 / 任务图"]

    V --> D["P1 编排引擎<br/>并行 / 条件跳过 / 有限返工 / 执行控制"]

    D --> E["P4 沙箱执行<br/>实现节点"]

    E --> F["P3 评审<br/>评审节点"]

    F --> G["P3 评分<br/>评分节点"]

    G -->|达标| H["交付"]

    G -->|不达标回流| E

    D -.贯穿.-> I["可视化流程图 + 运行报告 + 产物<br/>代码 / 文档 / 测试"]

    F -.-> I
    G -.-> I
    I -.-> H
```

## 支撑层（P5 / P6 附加骨架）

```mermaid
flowchart LR
    subgraph P6附加骨架
        P6["P6 骨架底座<br/>app.js · src/db · src/routes · CI"]
        P5["P5 前端<br/>frontend/ · 状态展示 · SSE"]
    end
    P6 -.承载服务与接口.-> B
    P6 -.承载服务与接口.-> D
    P6 -.承载服务与接口.-> E
    P6 -.承载服务与接口.-> F
    P6 -.承载服务与接口.-> G
    P5 -.读取状态/事件展示.-> I
```

## 各节点与落点对照（Python 实现现状 vs Node 可选落点）

| 图中节点 | 角色 | Python 实现现状 | Node 可选落点（非必须） | 依据契约 |
| --- | --- | --- | --- | --- |
| 输入需求 | — | 需求输入流程 | `requirement` 表 | 表字段 |
| 分解 Agent | P2 | ✅ 已实现 `orchestrator/decomposer/*.py`（分解器/模型网关/三项校验） | `src/services/decompose.js` | `orchestrator/contracts/task-graph.md` |
| 任务树 + 依赖图 + 验收标准 | P2 产物 | ✅ 已实现（分解器产出结构化 DAG） | `dag_graph.tasks_json` | `data-contracts.md` TaskGraph/TaskNode |
| 编排引擎 | P1 | ✅ 已实现 `orchestrator/core/*.py` | `src/services/*.js` | `state-machine.md`、`interface-contracts.md` |
| 实现节点（沙箱） | P4 | ✅ 已实现 `orchestrator/sandbox/*.py`（执行/重试/转人工/产物） | `src/services/sandbox.js` | `agent-policy.md`、`error_memory_contract.md` |
| 评审节点 | P3 | ✅ 已实现 `orchestrator/quality/gate.py`（计划评审） | `src/services/review.js` | `docs/p3-quality-gate.md` |
| 评分节点 | P3 | ✅ 已实现 `orchestrator/quality/review.py`（产物复核） | `src/routes/score.js` | `docs/p3-quality-gate.md` |
| 达标交付 / 不达标回流 | P1 状态机 | ✅ 已实现 `orchestrator/core/state_machine.py` | `src/services/state-machine.js` | `state-machine.md` |
| 可视化 + 报告 + 产物 | P5/P6 | ✅ P5 七页前端、SVG/Mermaid、运行报告已实现；real 模式待 P6 路由联调 | `frontend/`、`runtime_event` 表 | `data-contracts.md` RuntimeEvent |
| 路由与挂载 | P6 | — | `app.js`、`src/routes/` | `/api` 前缀冻结 |

## 说明

- 图中"达标→交付 / 不达标回流"对应 P1 状态机：`REVIEW --APPROVE--> COMPLETED`（达标），`REVIEW --REQUEST_CHANGES--> READY`（不达标回流重做），Python 版已实现。
- 项目的正式实现是 Python（`orchestrator/`），其中 **P1-P5 已完成**；P5 前端默认使用 mock 数据，P6 仍负责 real 接口与持久化联调。
- `runtime_event` 表是 Node 骨架为事件流预留的表（非 Python 主体依赖）。
