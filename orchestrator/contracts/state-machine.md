> 契约依据文档（原 main 分支的 P1 契约）：定义本次项目的数据结构、接口、状态与错误码语义，Node 实现以其为准（语言为 Python 签名，仅表达语义）。落地映射见 `docs/contract_v1.md`，运行入口为 `npm run dev`。

# P1 任务状态机

## 状态

### 正常主链

```text
PLANNED（待规划）
→ WAITING（待就绪）
→ READY（就绪）
→ RUNNING（执行中）
→ REVIEW（待审核）
→ COMPLETED（已完成）
```

### 控制结果

- `FAILED`：执行失败，可重试。
- `PAUSED`：人工暂停。
- `SKIPPED`：条件跳过的终态；下游汇合节点可以继续。
- `CANCELLED`：取消，终态。

## 迁移表

| 当前状态 | 事件 | 目标状态 |
| --- | --- | --- |
| PLANNED | QUEUE | WAITING |
| WAITING | MARK_READY | READY |
| READY | START | RUNNING |
| RUNNING | SUBMIT_REVIEW | REVIEW |
| REVIEW | APPROVE | COMPLETED |
| RUNNING | FAIL | FAILED |
| FAILED | RETRY | READY |
| REVIEW | REQUEST_CHANGES | READY |
| WAITING/READY/RUNNING | PAUSE | PAUSED |
| PAUSED | RESUME | READY |
| WAITING/READY | SKIP | SKIPPED |
| 非终态 | CANCEL | CANCELLED |

`COMPLETED`、`SKIPPED` 和 `CANCELLED` 为终态，不接受后续迁移。

## 多轮调度中的自动推进

- `PLANNED` 任务在编排循环启动时执行 `QUEUE`，进入 `WAITING`。
- `WAITING` 任务的依赖全部为 `COMPLETED` 或已条件跳过时执行 `MARK_READY`，进入 `READY`。
- P4 只执行 `READY` 任务，成功返回 `REVIEW`。
- P3 审核决定 `REVIEW → COMPLETED` 或 `REVIEW → READY`。
- 只有 `COMPLETED` 或 `SKIPPED` 满足下游依赖；`REVIEW` 不能提前放行依赖任务。

## 已知口径差异

分工表只写“五种状态”，没有列出名称；详细设计 6.2 列出六个主链状态，并描述失败、暂停、取消控制操作。当前契约采用更具体的详细设计。评审确认后若需缩减为五种，只调整枚举和迁移表，接口保持 `transition_task` 不变。
