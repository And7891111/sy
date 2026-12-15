# P4 执行契约：结果、尝试记录与验证报告

> 本契约定义 P4 交给 P1 / P3 / P5 / P6 的字段口径。字段只增不改；删除或改名属于破坏性变更。
> 实现位置：`orchestrator/sandbox/dev_handler.py`、`attempts.py`、`verifier.py`、`workspace.py`。

## 1. 执行结果（P4 → P1 / P3）

`TaskHandler.execute(task, attempt_no)` 返回字典，`schema = "p4.execution-result/1.0"`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `schema` | string | 固定 `p4.execution-result/1.0` |
| `task_id` | string | 任务编号（等于节点编号） |
| `attempt_no` | int | 尝试编号，必须与 P1 `RunRecorder` 分配的一致 |
| `status` | string | `SUCCEEDED` / `FAILED`（`FAILED` 仅表示验证未通过或生成失败，执行本身已完成） |
| `generator` | string | `mock` / `real` |
| `workspace` | string | 本次尝试工作区引用 |
| `artifact` | string | 主产物引用（P3 只需要一个入口时用它） |
| `artifacts` | string[] | 全部产物引用（不含缓存与说明文件） |
| `logs` | string[] | 验证命令日志引用 |
| `verification` | object | `status`、`report`、`markdown`、`junit`、`checks[]`、`tests{}` |
| `criterion_results` | object | 验收条件 → 是否通过（键必须与 P3 `PlannedTask.criteria` 一致） |
| `test_results` | object | 测试编号 → 是否通过（键必须与 `PlannedTask.test_ids` 一致） |
| `evidence_refs` | string[] | 证据引用合集（报告 + 产物） |
| `duration_ms` | int | 本次尝试总耗时 |
| `input_refs` | string[] | 输入快照引用 |
| `dependency_seed` | object/null | 上游依赖注入清单（`copied`、`manifest_ref`、`sources[]`；`sources[]` 含 `task_id` / `attempt_no` / `verification_status` / `files[]{path,sha256,size_bytes}`、`missing`） |
| `checkpoint` | object/null | 检查点摘要（`checkpoint_id`、`archive_ref`、`digest`…） |
| `self_check` | string | `verified` / `verification_failed`，表示证据是否由真实验证产生 |

约束：

- `criterion_results` / `test_results` 只允许写"实际验证过的事实"：未验证的键必须
  为 `false` 或不出现在字典里，不得默认通过。
- 验证不通过不抛异常，由 P3 判定退回；抛异常只用于生成失败（E01/E04/E05）。
- `artifact` 与 `verification.report` 必须同时可打开，否则本次尝试不算交付。
- `dependency_seed` 为空表示本任务无前置依赖，或前置任务尚未产出任何文件。

## 2. 尝试记录（P4 → P1 / P5 / P6）

落盘 `artifacts/runs/<run_id>/attempts.json`（`schema = "p4.attempts/1.0"`）与只追加的
`attempts.jsonl`。

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `run_id` | string | 运行编号 |
| `task_id` | string | 任务编号 |
| `attempt_no` | int | 对 `(run_id, task_id)` 唯一，从 1 连续递增，重复或跳号拒绝 |
| `status` | string | `RUNNING` / `SUCCEEDED` / `FAILED` |
| `phase` | string | `EXECUTION`（讨论阶段评估不占尝试编号） |
| `started_at` / `finished_at` | ISO 8601 | 起止时间 |
| `duration_ms` | int | 耗时 |
| `input_refs` | string[] | 输入快照（任务 + 规格 + 设计 + 返工意见） |
| `output_refs` | string[] | 产物引用 |
| `log_refs` | string[] | 验证日志引用 |
| `report_ref` | string | 验证报告引用 |
| `verification_status` | string | `VERIFIED` / `VERIFICATION_FAILED` / `NOT_VERIFIED` |
| `error` | object/null | `{code, message, details}` |
| `ai_calls` | object[] | 见下表 |
| `retry_of` | int/null | 第 2 次及以后指向上一次尝试编号 |

`ai_calls[]`（每次模型调用一条，含失败与本地 mock 生成）：

| 字段 | 说明 |
| --- | --- |
| `call_id` | 调用编号，形如 `AI-developer-0003` |
| `role` | 统一角色名（`product` / `architect` / `developer` / `quality` / `ux` / `pm`） |
| `mode` | `real` / `mock` |
| `status` | `SUCCEEDED` / `FAILED` |
| `duration_ms` | 调用耗时 |
| `prompt_chars` / `completion_chars` | 输入输出规模 |
| `request_ref` / `response_ref` | 输入输出摘要指纹（不存全文） |
| `error_code` / `error_message` | 失败时的错误码与可读原因 |

查询口径（作业3 验收）：

```python
ledger.first("T-01")              # 首次执行
ledger.retries("T-01")            # 重试记录
AttemptLedger.load(run_id).first("T-01")   # 重启后仍可查
```

## 3. 验证报告（P4 → P3 / P5）

`reports/verification.json`，`schema = "p4.verification/1.0"`：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `report_id` | string | `VR-<run_id>-<task_id>-a<attempt_no>` |
| `status` | string | `PASSED` / `FAILED` / `SKIPPED` |
| `checks[]` | object[] | `check_id`、`kind`（compile/test/command）、`status`、`exit_code`、`duration_ms`、`log_ref`、`summary`、`details` |
| `tests` | object | `total` / `passed` / `failed` / `skipped`、`declared_ids{}`、`cases[]` |
| `artifacts` | object | `json` / `markdown` / `junit` / `workspace` 引用 |

`tests.cases[]` 字段：`test_id`（`classname::name`）、`name`、`status`、`duration_ms`、
`message`、`file`。

测试编号映射：测试文件用 `TEST_IDS = [...]` 声明覆盖的编号；该文件全部用例通过
才判 `test_results[编号] = true`。环境缺少 pytest 时检查项记 `SKIPPED`，报告不得
因此判为通过。

## 4. 错误码映射

| 触发 | 异常 | 冻结错误码 | 重试 |
| --- | --- | --- | --- |
| 网关 5xx / 429 / 连接失败 / 命令超时 | `SandboxTimeoutError` | `AGENT_TIMEOUT`（E01） | 是（≤2 次尝试） |
| 空回复 / 非 JSON / 缺字段 / 空产物 | `SandboxOutputFormatError` | `AGENT_OUTPUT_FORMAT_INVALID`（E04） | 是（≤2 次尝试） |
| 输出达到 `max_tokens` 被截断（`finish_reason=length`） | `SandboxOutputFormatError` | `AGENT_OUTPUT_FORMAT_INVALID`（E04，`details.finish_reason=length`） | 是（≤2 次尝试），同时须调高额度 |
| 产物命中高危模式 | `SandboxSecurityError` | `HIGH_RISK_SECURITY_ISSUE`（E05） | 否，转人工 |
| 网关 4xx（认证 / 配额） | `SandboxError` | `INTERNAL_ERROR` | 否，转人工 |
| 工作区越界 / 补丁不匹配 / 归档损坏 | `WorkspaceError` | `WORKSPACE_INVALID` | 否，转人工 |
| 验证命令越权 / 无法启动 | `VerificationError` | `VERIFICATION_UNAVAILABLE` | 否，转人工 |
| 尝试编号重复或跳号 | `AttemptLedgerError` | `ATTEMPT_LEDGER_CONFLICT` | 否，转人工 |

验证"不通过"不是异常：它表现为 `verification.status = FAILED` 与
`test_results[编号] = false`，由 P3 判定是否退回。

JSON 解析口径：字符串内的裸换行/制表符按 `strict=False` 容忍（模型常见），
只有结构性非法才判 E04；截断单独判 `finish_reason=length`，不与"格式写错"混判。

## 5. 目录与隔离约定

```text
artifacts/runs/<run_id>/<task_id>/attempt-<n>/
    workspace/  inputs/  logs/  reports/  checkpoints/
```

- 同一 `(run_id, task_id, attempt_no)` 只对应一个工作区，重试不复用；
- 工作区隔离不等于"从零开始"：执行前把每个前置任务**最近一次通过验证**的产物
  注入本尝试工作区，清单写入 `inputs/dependency-seed.json`（含每个文件的
  `sha256`），已存在的同名文件不覆盖（本任务产物优先）。这样 `from app.t_01
  import ...` 这类跨任务引用在验证时能真正解析；注入内容不算本任务产物，
  不进 `artifacts`；
- 写入路径必须落在工作区内，绝对路径与 `..` 一律拒绝；
- 验证子进程环境不包含 `LLM_*` 与 `*_KEY / *_TOKEN / *_SECRET / *_PASSWORD`；
- 检查点归档只允许恢复到创建它的尝试目录，不跨运行恢复。

## 6. 重试时的输入口径

第 2 次及以后的尝试，`inputs/input-snapshot.json` 的 `extra.feedback` 必须包含
上一次尝试的真实验证失败摘要（错误码、失败检查项、失败用例与消息），不能只在
"再生成一次"。否则重试不可解释，也无法证明 P3 退回真的被消费。

## 7. 变更记录

- v1.0 初始版本。
- v1.1 增加 `dependency_seed`、依赖产物注入规则、截断错误识别与重试返工口径。
