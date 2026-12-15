> 契约依据文档（原 main 分支的 P1 契约）：定义本次项目的数据结构、接口、状态与错误码语义，Node 实现以其为准（语言为 Python 签名，仅表达语义）。落地映射见 `docs/contract_v1.md`，运行入口为 `npm run dev`。

# P1 错误码

| code | HTTP 语义 | 场景 |
| --- | --- | --- |
| `TASK_GRAPH_INVALID` | 422 | 图校验失败 |
| `INVALID_TASK_TRANSITION` | 409 | 当前状态不允许该事件 |
| `LOOP_CONTRACT_VIOLATION` | 500 | execute/review 返回了不同任务或修改了只读字段 |
| `DUPLICATE_TASK_ID` | 校验问题 | 任务编号重复 |
| `UNKNOWN_DEPENDENCY` | 校验问题 | 依赖任务不存在 |
| `SELF_DEPENDENCY` | 校验问题 | 任务依赖自身 |
| `CYCLIC_DEPENDENCY` | 校验问题 | 依赖成环 |
| `EMPTY_TASK_ID` | 校验问题 | 任务编号为空 |
| `EMPTY_TASK_TITLE` | 校验问题 | 标题为空 |
| `EMPTY_TASK_ROLE` | 校验问题 | 角色为空 |
| `DUPLICATE_RUN_ID` | 409 | 运行编号重复 |
| `RUN_NOT_FOUND` | 404 | 运行不存在 |
| `RUN_ALREADY_FINISHED` | 409 | 已结束运行再次变更 |
| `RUN_HAS_ACTIVE_NODES` | 409 | 仍有活动节点时结束运行 |
| `NODE_RUN_NOT_FOUND` | 404 | 找不到指定节点尝试 |
| `NODE_ALREADY_FINISHED` | 409 | 节点尝试重复结束 |
| `DESIGN_NOT_FOUND` | 404 | Design Spec 不存在 |
| `DESIGN_STATUS_INVALID` | 409 | 当前设计状态不允许评审、确认或修订 |
| `DESIGN_NOT_CONFIRMED` | 409 | 未确认设计尝试交给 P2 |
| `DESIGN_TRACE_INVALID` | 422 | 需求或验收编号缺失、重复、越界 |
| `PRD_INVALID` | 400 | PRD 缺少编号、版本或唯一标识 |
| `HANDOFF_NOT_FOUND` | 404 | 设计交接记录不存在 |
| `HANDOFF_ALREADY_ACKNOWLEDGED` | 409 | PM 重复签收 |
| `RUN_SNAPSHOT_NOT_FOUND` | 404 | 运行版本快照不存在 |
| `RUN_SNAPSHOT_MISMATCH` | 409 | 控制器与快照的 run_id 不一致 |
| `VERSION_BINDING_INVALID` | 422 | 模板或规格缺少编号/版本 |
| `RUN_CONTROL_STATE_INVALID` | 409 | 当前控制状态不允许该操作 |
| `TASK_NOT_RETRYABLE` | 409 | 非 FAILED 任务请求重试 |
| `TASK_NOT_APPROVABLE` | 409 | 非 REVIEW 任务请求人工批准 |
| `CHECKPOINT_NOT_FOUND` | 404 | 检查点不存在 |
| `ARTIFACT_REFERENCE_INVALID` | 422 | 产物引用缺少运行、节点、尝试或地址 |
| `DUPLICATE_ARTIFACT_REFERENCE` | 409 | 同一尝试的产物引用重复绑定 |

错误体：

```json
{
  "code": "INVALID_TASK_TRANSITION",
  "message": "任务 T-01 不能从 PLANNED 执行 APPROVE",
  "details": {}
}
```
