> 契约依据文档（原 main 分支的 P1 契约）：定义本次项目的数据结构、接口、状态与错误码语义，Node 实现以其为准（语言为 Python 签名，仅表达语义）。落地映射见 `docs/contract_v1.md`，运行入口为 `npm run dev`。

# 异常记忆模块契约包（error_memory contract）

> 用途：把 `error_memory/` 模块对外暴露的数据结构、错误码与调用方式写成**可被他人直接引用的契约**，下游同学不需要读 Python 源码猜字段。
>
> 读者：P1（编入契约包、状态与事件）、P2（分解服务上报异常）、P4（运行时重试与转人工、写快照）、P5（前端渲染错误与告警）、P6（接口层与集成）。
>
> 稳定级别：**FROZEN v1.0**（字段只增不改，改名须走变更流程并通知全体）。
>
> 实现位置：`orchestrator/error_memory/exceptions.py`、`orchestrator/error_memory/error_memory.py`；
>
> 策略口径见 `orchestrator/agent-policy.md`。

## 1 契约范围

| 契约内容 | 是否冻结 | 说明 |
| ---- | ---- | ---- |
| `ExecutionSnapshot` 字段名与类型 | 是 | 只允许新增可选字段 |
| `ErrorObject` / `WarningItem` 结构 | 是 | 前端按此渲染，不得改层级 |
| 错误码 `code` 与 HTTP 状态映射 | 是 | 新增码须登记，不复用旧码语义 |
| 字段含义与写入时机 | 是 | 写错时机会导致半成品丢失 |
| 具体字段内部取值格式 | 否 | 由各模块自行约定，按 2.6 补充 |

## 2 数据结构

### 2.1 `ExecutionSnapshot`（一次请求的运行现场，仅内存）

| 字段 | 类型 | 可空 | 写入时机 | 谁写 | 前端可见 |
| ---- | ---- | ---- | ---- | ---- | ---- |
| `snapshot_id` | string | 否 | 请求进入时生成 | 接口层 | 是（用于拉现场） |
| `trace_id` | string | 是 | 请求进入时透传 | 接口层 | 是 |
| `spec_raw` | string | 否 | 请求进入时 | 接口层 | 否（原始输入不回显） |
| `workflow_input` | object / null | 是 | 请求进入时 | 接口层 | 否 |
| `spec_parsed` | object / null | 是 | 规格解析成功后（失败时保留半成品） | 分解服务 / P2 | 是（仅结构摘要） |
| `tasks_partial` | array / null | 是 | 任务每产出一批即回填 | 分解服务 / P2 | 是（仅编号与状态） |
| `result_full` | object / null | 是 | 全流程成功后 | 接口层 | 是 |
| `warnings` | `WarningItem[]` | 否（默认空数组） | 告警产生时追加 | 编排器 / 审查节点 | 是 |
| `attempts` | `AttemptRecord[]` | 否（默认空数组） | 每次尝试结束追加 | 运行时 P4 | 是（次数与结论） |
| `timestamp` | number（float，秒） | 否 | 请求进入时 | 接口层 | 否 |

> 生命周期：仅保存在服务进程内存，**进程销毁即丢失**；只保留最近一次执行快照，不做多轮历史存储；**不写磁盘、不入库**。

### 2.2 `AttemptRecord`（尝试记录，由运行时追加）

| 字段 | 类型 | 含义 |
| ---- | ---- | ---- |
| `attempt_no` | int | 尝试编号，从 1 开始，由编排器 / 运行时维护 |
| `task_id` | string | WBS 任务编号，如 `T-02` |
| `exception_id` | string | E01～E07 |
| `exception_code` | string | 机器可读错误码，见第 3 节 |
| `outcome` | string | `success` / `timeout` / `invalid_output` / `failed` |
| `has_side_effect` | bool | 本次尝试是否已产生写入 / 提交 |
| `rerunnable` | bool | 是否可安全重跑 |
| `log_ref` | string | 本次日志定位标识；首次失败日志须永久保留引用 |
| `duration_ms` | int | 本次尝试耗时 |

### 2.3 `ErrorObject`（对外统一错误体）

| 字段 | 类型 | 必填 | 说明 |
| ---- | ---- | ---- | ---- |
| `code` | string | 是 | 大写下划线错误码，见第 3 节 |
| `message` | string | 是 | 面向用户的中文提示，不含堆栈、不含文件绝对路径 |
| `details` | object | 是（可为空对象 `{}`） | 结构化现场信息，按错误码约定字段，见 3.1 |

### 2.4 `WarningItem`（非阻断告警）

| 字段 | 类型 | 必填 | 说明 |
| ---- | ---- | ---- | ---- |
| `level` | string | 是 | 固定 `warning` |
| `code` | string | 是 | 告警码，如 `STYLE_HINT`、`NAMING_CONVENTION` |
| `message` | string | 是 | 一句话说明 |
| `location` | object | 否 | `{"task_id","file","line"}`，缺项可省略 |

### 2.5 `DecisionResult`（监控判定结果，供编排器消费）

| 字段 | 类型 | 说明 |
| ---- | ---- | ---- |
| `exception_id` | string | E01～E07 |
| `level` | string | `fatal` / `recoverable` / `warning` |
| `auto_action` | string | `retry` / `block` / `warning_only` / `none` |
| `hit_rule` | string | `L01` / `L02` / `-` |
| `escalate` | bool | 是否转人工 |
| `escalate_reason` | string | 转人工原因 |
| `snapshot_ref` | string | `snapshot_id`，前端据此拉现场 |

### 2.6 `details` 字段约定（按错误码）

| 错误码 | `details` 必含字段 | 可选字段 |
| ---- | ---- | ---- |
| `CYCLIC_DEPENDENCY` | `cycle_task_ids: string[]` | `detected_at: "wbs_validate"` |
| `MISSING_DEPENDENCY` | `task_id`、`missing_dependency_id` | `blocked_downstream: string[]` |
| `AGENT_TIMEOUT` | `task_id`、`attempt_no`、`retry_limit`、`rerunnable` | `first_failure_log`、`duration_ms` |
| `AGENT_OUTPUT_FORMAT_INVALID` | `task_id`、`attempt_no`、`retried_count` | `output_excerpt`（截断 ≤ 200 字） |
| `HIGH_RISK_SECURITY_ISSUE` | `task_id`、`vuln_type` | `file`、`line`、`rule_id` |
| `WORKFLOW_SCHEMA_INVALID` | `field_path`、`expected_type` | `actual_value` |
| `WORKFLOW_REF_ERROR` | `field_path`、`invalid_ref_type`、`invalid_ref_value` | `available_refs` |
| `PAYLOAD_TOO_LARGE` | `limit_bytes`、`actual_bytes` | — |
| `EMPTY_SPEC` | `missing_fields: string[]` | — |
| `NO_USABLE_FEATURE` | `recognized_count` | `hint` |
| `INTERNAL_ERROR` | `incident_id` | —（严禁放堆栈、严禁放源码路径）【注：incident_id暂未实现，后续迭代补充】 |

## 3 错误码清单（冻结）

### 3.1 业务错误码

| code | 异常编号 | HTTP | 级别 | 是否允许自动重试 | 前端展示位置 |
| ---- | ---- | ---- | ---- | ---- | ---- |
| `EMPTY_SPEC` | —（入口校验） | 400 | fatal | 否 | 错误面板 |
| `NO_USABLE_FEATURE` | —（入口校验） | 422 | fatal | 否 | 错误面板 |
| `PAYLOAD_TOO_LARGE` | —（入口校验） | 413 | fatal | 否 | 错误面板 |
| `WORKFLOW_SCHEMA_INVALID` | E07 | 400 | fatal | 否 | 错误面板 + 字段路径高亮 |
| `WORKFLOW_REF_ERROR` | E07 | 422 | fatal | 否 | 错误面板 + 字段路径高亮 |
| `CYCLIC_DEPENDENCY` | E03 | 409 | fatal | 否 | 错误面板 + 依赖图高亮 |
| `MISSING_DEPENDENCY` | E02 | 422 | fatal | 否 | 错误面板 + 任务卡置灰 |
| `AGENT_TIMEOUT` | E01 | 422 | recoverable | 是（≤2 次） | 错误面板 + 任务卡重试态 |
| `AGENT_OUTPUT_FORMAT_INVALID` | E04 | 422 | recoverable | 是（≤1 次） | 错误面板 + 产物预览 |
| `HIGH_RISK_SECURITY_ISSUE` | E05 | 422 | fatal | 否 | 错误面板 + 阻断标识 |
| `INTERNAL_ERROR` | —（未预期异常） | 500 | fatal | 否 | 错误面板，仅显示通用提示 |

### 3.2 扩展码（由 Workflow `pre_checks` 产生，非模块内置）

| code | HTTP | 级别 | 说明 |
| ---- | ---- | ---- | ---- |
| `FILE_TOO_LARGE_FOR_REVIEW` | 422 | fatal | 单文件超过 `max_lines`，派发前拦截并要求拆分（见 `engineering-log/memory-rule-example.md`） |
| `FILE_HEADER_COMMENT_MISSING` | 422 | fatal | Python 文件缺文件头注释块，解析前拦截 |

> 扩展码由配置驱动：新增时只改 Workflow JSON，不改代码；但必须在本文登记一行，否则前端无法配置文案。

## 4 接口清单

### 4.1 模块内部接口（Python）

| 接口 | 签名要点 | 调用方 | 契约保证 |
| ---- | ---- | ---- | ---- |
| 抛出业务异常 | `raise XxxError(..., details={...})` | P2 分解服务、审查节点、编排器 | 每个异常类绑定固定 `code` + `http_status`，不得在业务层自拼 error JSON |
| 包装异常 | `ErrorMemoryHandler.wrap_exception(exc, snapshot)` | 接口层最外层 | 返回 `(error_object, http_status)`，未知异常一律降级为 `INTERNAL_ERROR` 且不泄露堆栈 |
| 创建 / 保存快照 | `ExecutionSnapshot(...)` → `global_session_memory.save_snapshot(snap)` | 接口层 | 请求进入即创建，覆盖式保存最近一次 |
| 拉取现场 | `global_session_memory.get_latest()` | 接口层 / 调试 | 返回快照或 `None`，不抛异常 |
| 追加告警 | `snap.warnings.append(WarningItem)` | 编排器 / 审查节点 | 不抛异常、不改变成功状态 |
| 追加尝试 | `snap.attempts.append(AttemptRecord)` | 运行时 P4 | 只追加不改写历史，首次失败记录不可覆盖 |

### 4.2 对外 HTTP 契约

| 接口 | 方法 | 成功返回 | 失败返回 |
| ---- | ---- | ---- | ---- |
| `/api/generate` | POST | `{"result": {...}, "warnings": [...], "snapshot_id": "..."}` | `{"error": {code, message, details}}` + 对应 HTTP 状态 |

约定：
1. 失败时 HTTP 状态码取第 3.1 节映射，**不统一返回 200**；
2. 成功时 `warnings` 必存在（可为空数组），前端可直接遍历；
3. `snapshot_id` 始终返回，便于前端在合并后仍能拉取现场。

## 5 JSON 样例（P5 / P6 可直接当 mock）

### 5.1 成功且带告警（E06 路径）

```json
{
  "result": {
    "final_review": "final_review.md",
    "decision": { "critical_count": 0, "route": "merge" }
  },
  "warnings": [
    {
      "level": "warning",
      "code": "STYLE_HINT",
      "message": "函数命名不符合 snake_case 规范",
      "location": { "task_id": "T-01", "file": "utils.py", "line": 42 }
    }
  ],
  "snapshot_id": "snap-20261120-150412-a1"
}
```

### 5.2 循环依赖（E03，409）

```json
{
  "error": {
    "code": "CYCLIC_DEPENDENCY",
    "message": "检测到任务依赖成环，已停止本轮派发",
    "details": {
      "cycle_task_ids": ["T-02", "T-04"],
      "detected_at": "wbs_validate",
      "has_partial_spec": true,
      "has_partial_tasks": false
    }
  }
}
```

### 5.3 超时耗尽重试（E01，422）

```json
{
  "error": {
    "code": "AGENT_TIMEOUT",
    "message": "T-02 逻辑审查调用超时，已用完 2 次重试额度",
    "details": {
      "task_id": "T-02",
      "attempt_no": 2,
      "retry_limit": 2,
      "rerunnable": true,
      "first_failure_log": "T-02.att1.log",
      "has_partial_spec": true,
      "has_partial_tasks": true
    }
  }
}
```

### 5.4 Workflow 配置非法（E07，400）

```json
{
  "error": {
    "code": "WORKFLOW_SCHEMA_INVALID",
    "message": "Workflow 配置中存在类型错误的字段，已阻断加载",
    "details": {
      "field_path": "pre_checks[0].args.max_lines",
      "expected_type": "integer",
      "actual_value": "\"1200\""
    }
  }
}
```

### 5.5 内部异常（500，对外屏蔽堆栈）

```json
{
  "error": {
    "code": "INTERNAL_ERROR",
    "message": "服务内部错误，请稍后重试或联系负责人",
    "details": { "incident_id": "INC-20261120-0031" }
  }
}
```

## 6 前端可见字段（P5 白名单 / 黑名单）

| 允许下发 | 禁止下发 |
| ---- | ---- |
| `code`、`message` | 任何 Python 堆栈、异常类名 |
| `details.cycle_task_ids`、`details.task_id`、`details.missing_dependency_id` | 服务器绝对路径、内网地址、密钥片段 |
| `details.has_partial_spec`、`details.has_partial_tasks` | `spec_raw` 原文（原文仅服务端留存） |
| `details.first_failure_log`（仅日志标识，不含内容） | 日志全文（前端按标识另行申请） |
| `warnings[]`、`attempt_no`、`retry_limit` | 其他请求的 `trace_id`、`snapshot_id` |

> P5 渲染原则：`code` 驱动文案与图标，`details` 驱动定位跳转，`warnings` 走独立告警列表且**不影响成功态展示**。

## 7 与 P1 契约的对齐项（需 P1 确认后冻结）

| 项 | 本契约现状 | 需要 P1 确认 |
| ---- | ---- | ---- |
| 任务状态枚举 | 本文只使用 `success` / 待执行 / 执行中 / 失败 / 待人工 的语义描述 | 五种状态的正式命名与迁移名，确认后本契约改用其枚举值 |
| 事件流字段 | `AttemptRecord` 自成一表 | 是否需要并入 P1 的事件流 schema（若并入，本表降级为事件子结构） |
| 错误码命名 | 大写下划线，模块已实现 | 与 P1 契约包错误码是否合并为统一清单 |
| 运行与节点运行记录 | 快照仅在内存，不落库 | P1 是否需要持久化的运行记录（若需要，快照与其映射关系需另定，模块本身仍不写盘） |

## 8 变更记录

| 版本 | 日期 | 变更 | 影响方 |
| ---- | ---- | ---- | ---- |
| v1.0 | 2026-11-20 | 首版契约：快照 / 尝试记录 / 错误体 / 告警 / 判定结果、11 个业务错误码、2 个扩展码、HTTP 契约与前端白名单 | P1、P2、P4、P5、P6 |

变更流程：新增字段 = 追加可选字段并登记；改名字段或改语义 = 升版本 + 通知全体 + 同步 `orchestrator/agent‑policy.md` 与 `orchestrator/error_memory/exceptions.py`。

