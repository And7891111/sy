# P4 开发 Agent、模型接入与执行工具（作业3）

## 1. 本阶段交付

作业3 中 P4 负责"从已确认规格到真实执行证据"的落地层：

```text
五角色 + PM 共用 AI 调用（统一参数 / 超时 / 错误 / 返回 / 密钥来源）
  -> 开发 Agent 讨论态：实现难点与依赖评估
  -> 开发 Agent 执行态：读取规格与设计，产出代码或补丁
  -> 按 run / task / attempt 隔离的工作区
  -> 验证执行器：编译 + 测试，日志 / 退出码 / 机器可读报告
  -> 尝试台账：独立尝试编号、耗时、输入输出引用、错误
  -> 向 P1 返回执行状态，向 P3 提交产物与证据
  -> 检查点创建与恢复
```

本阶段新增与修改的代码：

| 范围 | 文件 | 说明 |
| --- | --- | --- |
| 共用 AI 调用模块 | `orchestrator/sandbox/ai_client.py` | 五角色 + PM 统一入口、错误映射、调用记录 |
| 开发 Agent | `orchestrator/sandbox/dev_agent.py` | `assess()` 讨论评估、`implement()` 产出代码或补丁 |
| 隔离工作区与检查点 | `orchestrator/sandbox/workspace.py` | 三级目录、越界防护、unified diff、zip 检查点 |
| 验证执行器 | `orchestrator/sandbox/verifier.py` | 编译/测试执行、日志、junit、机器可读报告 |
| 尝试台账 | `orchestrator/sandbox/attempts.py` | 尝试编号、耗时、引用、首次/重试查询、落盘 |
| 执行处理器 | `orchestrator/sandbox/dev_handler.py` | 把上述模块串成 P4 的 `TaskHandler` |
| 执行器修正 | `orchestrator/sandbox/executor.py` | 尝试编号改由 P1 `RunRecorder` 分配，P3 退回后继续递增 |
| 全链路演示 | `orchestrator/p4_assignment3_demo.py` | 讨论 → 执行 → 首次失败 → 退回 → 重试 → 证据 |
| 契约 | `orchestrator/contracts/p4-execution.md` | 结果、尝试、验证报告、错误码口径 |
| 测试 | `orchestrator/tests/test_ai_client.py`、`test_p4_workspace.py`、`test_p4_verifier.py`、`test_p4_assignment3_flow.py` | 40 项（11 + 13 + 6 + 10） |

## 2. 共用 AI 调用模块

五个角色（产品 / 架构 / 开发 / 测试质量 / 体验设计）与 PM 节点共用一个
`AIClient`，调用方不再各自拼 HTTP、各自解析响应。

```python
from orchestrator.sandbox.ai_client import AIClient, AIConfig, shared_client

client = shared_client()                      # 进程内共享，密钥只配置一次
reply = client.call("architect", "输出模块与接口")
payload, data = client.call_json("product", "给出功能范围与优先级")
```

统一口径：

| 维度 | 规则 |
| --- | --- |
| 参数 | `call(role, prompt, system=None, temperature=None, timeout_s=None, json_mode=False)` |
| 角色画像 | `role_profile(role)` 决定 system 提示词、temperature、max_tokens、超时；任务图角色名（`backend`/`tester`/`reviewer` 等）自动收敛 |
| 超时 | `LLM_TIMEOUT_S` 全局默认，`LLM_TIMEOUT_<ROLE>` 按角色覆盖，单次调用可再覆盖；开发角色默认 180s |
| 返回 | `AIResponse`：`call_id / role / mode / model / content / duration_ms / finish_reason / usage / record` |
| 错误 | 5xx、429、连接失败、超时 → `SandboxTimeoutError`（E01，可重试）；空回复或响应结构非法 → `SandboxOutputFormatError`（E04，可重试）；其余 4xx → 不可重试，转人工 |
| 密钥 | 只从后端环境变量读取（进程环境或工作区 `.env`，后者已 gitignore），不进入请求参数、不写日志；`describe()` 只输出末四位 |
| 调用记录 | 每次调用（含失败与本地 mock 生成）产出一条 `AICallRecord`，含耗时、输入/输出摘要指纹与错误码 |

无密钥自动进入 mock：不发网络请求，返回确定性内容，CI 与本地演示不依赖外部服务。

## 3. 开发 Agent

### 讨论态：评估实现难点与依赖

```python
agent = DevAgent(client)
assessment = agent.assess(
    task,
    spec_summary=..., design_summary=..., peers=["产品", "架构", "测试质量", "体验设计"],
)
```

`ImplementationAssessment` 字段：`difficulty`（low/medium/high）、`effort_hours`、
`risk_level`、`risks`、`dependencies`、`expected_files`、`open_questions`、`approach`。
真实模式要求模型返回 JSON（`call_json`），解析失败按 E04 处理；mock 模式用确定性规则
（依赖数量、交付物关键词）给出评估，同一任务两次评估一致。

### 执行态：读取规格与设计，产出代码或补丁

```python
implementation = agent.implement(
    task, workspace, attempt_no=2,
    spec_summary=..., design_summary=..., feedback="上次测试断言失败", test_ids=("TEST-T-01",),
)
```

- 模型可返回整文件（`{"files":[{"path","content"}]}`）或 unified diff
  （`{"patch": "--- a/… +++ b/… @@ …"}），两种都会落到隔离工作区；
- 路径规则：必须相对工作区根目录，禁止绝对路径与 `..`，扩展名受白名单约束；
- 返工意见（P3 退回原因）进入提示词，第 2 次尝试据此修正——这是"重试真的改了东西"的依据；
- 生成后的说明写入 `dev-agent-notes.md`，与产物一起进证据链。

## 4. 隔离工作区与检查点

```text
artifacts/runs/<run_id>/<task_id>/attempt-<n>/
    workspace/    本次尝试独占的代码目录（验证命令的 cwd）
    inputs/       任务、规格、设计输入快照（输入引用）
    logs/         每条验证命令的完整输出与退出码
    reports/      verification.json / verification.md / junit.xml
    checkpoints/  检查点 zip + manifest
```

- 重试不覆盖上一次目录，首次失败的产物、日志与报告始终可回查；
- 所有写入先解析路径再校验是否越出工作区，越界抛 `WorkspaceError`；
- 补丁应用不依赖 git：解析 `@@` 头后按上下文定位并校验，上下文不一致直接拒绝，避免"打错位置"；
- `create_checkpoint()` 归档当前工作区（含 manifest 与摘要），`restore_checkpoint()`
  先清空本尝试目录再解包，只写回 `workspace/`，不触碰其他运行；
- 执行处理器在"生成完成"后自动打检查点：验证失败时可以回到刚生成的状态复查。

### 隔离不等于从零开始：依赖产物注入

只把本任务文件放进工作区会制造一类假失败：真实模型写的 `from app.t_01 import ...`
在验证时必然 `ModuleNotFoundError`，看起来像"模型写错代码"，实际是工作区没给依赖。

现在的口径：

1. 执行前按 `task.dependencies` 找每个前置任务**最近一次通过验证**的尝试，把它的
   `workspace/` 拷贝进本次尝试（缓存与 `dev-agent-notes.md` 不算产物，跳过）；
2. 已存在的同名文件不覆盖，本任务自己的产物优先；
3. 注入清单写入 `inputs/dependency-seed.json`，每个文件带 `sha256` 与来源
   `task_id / attempt_no / verification_status`，可回溯"这次到底看到了哪个上游版本"；
4. 提示词里同时给三样东西：工作区已有文件列表、上游模块源码、以及**用 AST 抽出的
   公开名称与签名总表**。只给文件名不够——模型会臆造 `query_run_attempts` 这类
   不存在的函数名；只给源码也不够——多依赖时会因预算被第一个模块吃光而漏掉后面的
   接口，所以接口总表先给全、源码再按模块均分预算。

## 5. 验证执行器

```python
report = Verifier(workspace).verify()
report.status            # PASSED / FAILED / SKIPPED
report.test_results(("TEST-T-01",))   # {"TEST-T-01": True}
```

执行内容：

| 检查 | 触发条件 | 结论口径 |
| --- | --- | --- |
| `compile` | 工作区含 `.py` | `python -m compileall -q .`，退出码非 0 即失败 |
| `pytest` | 工作区含 `test_*.py` / `*_test.py` | `python -m pytest -q --junit-xml …`，解析 junit 逐用例判定；环境未装 pytest 时标注 `SKIPPED`，不伪装通过 |
| 自定义命令 | 调用方显式传入 | 白名单模块（`compileall` / `pytest` / `unittest`）内执行 |

安全约束：只用白名单 Python 模块、不经 shell、`cwd` 固定在工作区、子进程环境剔除
`LLM_*` 与所有 `*_KEY / *_TOKEN / *_SECRET / *_PASSWORD`，产物代码拿不到后端密钥。

产物：

- `logs/<check>.log`：命令、退出码、耗时与完整输出；
- `reports/junit.xml`：pytest 原生机器可读结果；
- `reports/verification.json`：统一 schema（`p4.verification/1.0`），含检查项、
  用例明细、声明编号映射与证据引用；
- `reports/verification.md`：同一份报告的人读版本。

测试编号映射：测试文件用 `TEST_IDS = [...]` 声明覆盖的测试编号，报告的
`test_results()` 按"该文件全部用例通过"判定；未声明的编号如实记为未验证，
不臆造通过（P3 会因此退回，这是期望行为）。

## 6. 尝试台账与运行记录

```python
ledger = AttemptLedger("R-P4-A3")
attempt = ledger.start("T-01", attempt_no=2)         # 与 P1 RunRecorder 编号一致
ledger.add_ai_calls(attempt, client.calls[-1:])      # 本次尝试下的模型调用
ledger.finish(attempt, status="SUCCEEDED", output_refs=(...), report_ref=...)

ledger.first("T-01")      # 首次执行
ledger.retries("T-01")    # 重试记录
AttemptLedger.load("R-P4-A3").first("T-01")          # 重启后仍可查
```

- 编号对 `(run_id, task_id)` 唯一、从 1 开始、必须连续递增，重复或跳号直接拒绝
  （避免覆盖首次失败记录）；
- 每次尝试记录：状态、耗时、输入引用、输出引用、日志引用、验证报告引用、
  模型调用列表、错误、`retry_of`；
- 落盘 `artifacts/runs/<run_id>/attempts.json`（可整体比对）与 `attempts.jsonl`
  （只追加，用于回放）；
- 执行器修正：`attempt_no` 以 P1 `RunRecorder` 为准，P3 退回后重新执行继续
  用 2、3…… 编号，不会回到 1；这也让 P1 运行记录与 P4 台账编号一一对应。

## 7. 与各角色的接口

| 角色 | P4 提供的接口 | 下游用法 |
| --- | --- | --- |
| P1 | `TaskHandler.execute(task, attempt_no)` → 结果字典；`TaskExecutionResult.status` | 更新任务状态、触发评审与重试，`pause/retry` 后继续用新的尝试编号 |
| P3 | 结果里的 `criterion_results`、`test_results`、`artifacts`、`verification.report` | 直接构造 `ArtifactEvidence`，按证据判定放行/退回，不需再解析文件 |
| P5 | `verification.report`、`logs`、`attempts.json` | 执行台展示状态、日志、每次尝试与验证结论 |
| P6 | `artifacts/runs/**` 目录结构与 `attempts.json` schema | 事件桥接与历史回查持久化 |

`build_artifact_evidence(result)` 负责把结果转成 P3 的构造参数，
`DevAgentHandler` 与 P3 的 `review_artifact()` 之间不需要任何隐式约定。

## 8. 验收映射

| 作业3 要求 / 验收方式 | 实现与证据 |
| --- | --- |
| 封装现成 AI API，五角色与 PM 共用，统一参数/超时/错误/返回 | `AIClient` 单一入口；`test_ai_client.py`（8 项）覆盖错误映射、超时覆盖、密钥掩码；`test_real_mode_dev_agent_writes_model_produced_files` 校验 real 分支 |
| 密钥通过后端环境配置 | `AIConfig.from_env()` 只读环境/`.env`；`masked()` 只留末四位，测试断言明文不出现在摘要 |
| 开发 Agent 讨论时评估难点与依赖 | `DevAgent.assess()`；演示输出"难度 / 工作量 / 风险 / 依赖 / 待澄清问题"表 |
| 执行时读取规格与设计产出代码或补丁 | `DevAgent.implement()` 支持整文件与 unified diff；`test_apply_patch_*` 覆盖补丁路径 |
| 按运行隔离的工作区 | `RunWorkspace` 三级目录；`test_attempts_are_isolated_directories`、越界拒绝测试 |
| 保存日志、退出结果、机器可读测试报告 | `Verifier.verify()` 产出 `verification.json` + `junit.xml` + `logs/*.log`；`test_passing_project_reports_machine_readable_evidence` |
| 检查点创建与恢复 | `create_checkpoint()` / `restore_checkpoint()`；`test_checkpoint_restore_returns_to_created_state`、演示会实际恢复并比对文件 |
| 每次调用与重试独立尝试编号 | `AttemptLedger`；`test_attempt_numbers_must_increase_monotonically` |
| 记录耗时、输入输出引用与错误 | 尝试记录与 `AICallRecord` 均含这些字段；`test_execution_result_carries_attempt_and_evidence_refs` |
| 向 P1 返回执行状态 | `SandboxExecutor` 消费结果推进状态机；`test_orchestration_retries_after_gate_return_and_keeps_evidence` 校验 P1 节点记录为 1、2 两次尝试 |
| 向 P3 提供产物与证据 | `build_artifact_evidence()`；`test_execution_result_feeds_p3_gate_without_missing_criteria` 断言不报 `MISSING_CRITERIA` 且判 PASS |
| 能打开一次真实 AI 调用的产物与对应验证报告 | 2026-11-29 用 `deepseek-chat` 实跑：`artifacts/runs/R-P4-A3/T-01/attempt-2/workspace/app/t_01.py` 与同目录 `reports/verification.json`；摘要见第 11 节 |
| 能分别查到首次执行与重试的记录 | `ledger.first()` / `ledger.retries()` / `AttemptLedger.load()`；`test_first_attempt_and_retry_are_separately_queryable_and_persisted` |
| 任务依赖必须真的可用（跨任务 import 能通过验证） | `RunWorkspace.seed_from()` + `dependency_seed`；`test_dependency_artifacts_are_seeded_into_downstream_workspace`、`test_seed_from_copies_upstream_sources_and_records_digest` |
| 重试必须消费上一次的失败原因 | `_feedback_for()` 把上次失败摘要写进 `inputs/input-snapshot.json` 的 `extra.feedback`；`test_retry_receives_previous_failure_as_feedback` |

## 9. 演示

```powershell
# 全量测试
python -m pytest -q

# P4 作业3 演示（无密钥为 mock，产物与证据真实落盘）
python -m orchestrator.p4_assignment3_demo

# 真实模型：把密钥写进后端环境（.env 已 gitignore）后重跑同一命令
#   LLM_API_KEY=... LLM_BASE_URL=https://api.deepseek.com/v1 LLM_MODEL=deepseek-chat
```

演示会展示：

- 五角色各调用一次 + PM 汇总，记录每次调用的编号、模式与耗时；
- 开发 Agent 对三个任务的实现评估；
- T-01 第 1 次尝试验证失败（演示用故障注入：故意留一处语法错误）→ P3 退回 →
  第 2 次尝试通过；T-02、T-03 各一次通过；
- 每个任务的隔离工作区、验证报告与检查点；
- 首次执行与重试分别可查的尝试台账。

运行摘要写入 `artifacts/reports/p4-assignment3-summary.md`，
原始数据在 `artifacts/runs/R-P4-A3/`（`artifacts/` 已 gitignore，需现场跑一次留证）。

## 10. 已知边界

- mock 模式不调模型，产物是确定性最小实现；real 模式已在 2026-11-29 用
  `deepseek-chat` 全链路跑通（见第 11 节），同一命令、同一字段，不需要改代码。
- 首次失败是**演示用故障注入**（`mock_defects={("T-01", 1): "syntax"}`，real 模式
  同样生效），目的是让"退回 → 重试 → 两次记录可查"可稳定复现，而不是靠模型随机写错；
  注入的缺陷会在 `dev-agent-notes.md` 与首轮验证日志里显式标注。
- 开发角色的 `max_tokens` 默认 8192（其他角色 2048），可用 `LLM_MAX_TOKENS` 或
  `LLM_MAX_TOKENS_<ROLE>` 覆盖；输出被截断时错误码仍是 E04，但 `details.finish_reason`
  为 `length`，避免误判成"模型不会写 JSON"。
- 验证执行器只跑 Python 生态（`compileall` / `pytest` / `unittest`）；前端产物
  目前只做编译级检查，前端构建与端到端测试不在本次范围。
- 检查点按尝试目录归档，不跨运行恢复；跨运行的"从旧检查点重开"仍由 P1
  `RunVersionStore` 负责。
- `AttemptLedger` 以 JSON 落盘，并发多进程写同一运行需外部加锁；单机演示足够，
  多实例部署应由 P6 持久化层接管。
- 旧的 `LLMHandler`（单文件产物处理器）保留给 `orchestrator.demo` 的历史链路，
  不产出 P3 证据；作业3 的正式执行入口是 `DevAgentHandler`。

## 11. 真实模式实测记录（2026-11-29）

命令：`python -m orchestrator.p4_assignment3_demo`（`.env` 配 `LLM_API_KEY` / `deepseek-chat`）

| 项目 | 结果 |
| --- | --- |
| 编排终态 | `COMPLETED`（P1 运行记录 4 条节点尝试） |
| 五角色 + PM | 6 次真实调用，`AI-product-0001` … `AI-pm-0006`，耗时 1.8s ~ 5.9s |
| T-01 第 1 次 | `VERIFICATION_FAILED`（compile + pytest 均失败，注入的语法错误）→ P3 `RETURN_TO_P4` |
| T-01 第 2 次 | `VERIFIED`，7 个用例通过 → P3 `PASS`（100 分） |
| T-02 第 1 次 | `VERIFIED`，15 个用例通过（含注入的 T-01 产物与上游测试） |
| T-03 第 1 次 | `VERIFIED`，31 个用例通过 |
| 检查点恢复 | `T-01-a1-…` 归档 3 个文件，恢复后与创建时逐字节一致 |
| 验收自查 | 五项全为 `true` |

用例数随模型产出的测试文件浮动（同一链路上一次运行为 8 / 18 / 44），
不影响"编译 + 测试通过才判 VERIFIED"的口径。

真实模式暴露并已修复的四个问题（mock 模式掩盖了它们）：

1. 工作区只有本任务文件 → 跨任务 `import` 在收集阶段直接失败：改为依赖产物注入；
2. 提示词只给文件名 → 模型臆造上游函数名：改为源码 + AST 公开接口总表；
3. 重试不带上次失败原因 → 模型重复同样的错：改为把失败摘要写进返工意见；
4. `max_tokens=2048` 截断 JSON、裸换行被判非法：开发角色放宽到 8192，
   JSON 解析改 `strict=False`，截断单独判 `finish_reason=length`。
