# AI 团队编码编排平台（Taskflow 课程项目）

本项目是软件工程课程综合项目：把「需求讨论 → 规格确认 → 真实模型评审 → 工作流编排 → 沙箱执行与验收 → 可运行交付物」做成一条可回查、可复现、可人工控制的本地工作台。Python 主线（P1–P6）负责编排内核、质量门禁、沙箱执行与持久化；P6 提供 Python 标准库单端口 HTTP API 与原生 JavaScript 工作台，无需前端构建工具即可运行。

**核心原则**：不伪造真实执行、不写假绿灯、确定性离线可复现、人工门禁不可绕过、差距如实说明。

## 项目定位

- 面向大学软件工程课程答辩与流程验证，不是线上生产部署。
- 课程目标是可复用的研发流程与可追溯证据链；具体业务应用是验证流程的案例，不是项目唯一目标。
- 两条执行路径明确区分：无密钥时走本地规则与确定性 mock（不声称生成实际软件）；配置 `LLM_API_KEY` 后走真实模型，并保留调用引用与 token 用量。
- 与仓库早期 1–6 号分工留档（`docs/team-roles.md`）不同，当前实现口径以 **P1 编排内核 / P2 分解 Agent / P3 质量门禁 / P4 沙箱执行 / P5 前端与报告 / P6 集成骨架** 为准。

## 当前已完成能力

| 模块 | 当前状态与主要能力 |
| --- | --- |
| P1 编排内核 | 架构 Agent、Design Spec 交接、版本锁定与 digest、执行控制（暂停/恢复/重试/取消）、条件编排、事件与运行记录、Mermaid 导出；`orchestrator/core/` |
| P2 分解 Agent | 需求规格解析、任务图与验收条件生成、循环/未知依赖/空交付物校验；`orchestrator/decomposer/` |
| P3 质量门禁 | 规则版计划评审（结构/交付物/验收条件/可追溯性四维打分，`PASS_SCORE=85`，退回上限 2）与产物复核；`orchestrator/quality/` |
| P4 沙箱执行 | 统一 OpenAI 兼容调用（角色画像、超时/限流重试、密钥脱敏）、开发 Agent（讨论评估 + 文件/补丁）、隔离工作区与依赖注入、验证执行器、尝试台账与检查点；`orchestrator/sandbox/` |
| P5 前端与报告 | 九页签 Studio 控制台、流程画布、DAG 波次、实时状态图、节点证据与运行时间线、离线资料工具与插件适配层；`frontend/` |
| P6 集成骨架 | 单端口 `ThreadingHTTPServer` + SQLite 持久化、五角色讨论生成规格、工程契约与验收用例、角色化真实模型评审、工作流版本冻结与试运行、可运行前后端交付物生成与冒烟、版本回退、送检检查与发布包；`p6/` |
| 诚实验收分级（最新） | 节点级 `verification`（`L1` 静态/规则、`L2` 真实执行与接口、`L3` 独立业务验收）与 `unverified_scopes`；人工门禁记录 `operator/comment/evidence_refs`，可选一次性 `challenge_id`；评审绑定 `version_digest`；无测试文件检查项标注 `compile-only / L1`，不冒充测试通过 |

完整工作流链路：

```text
项目输入 / Agent 讨论生成规格
→ 需求基线确认 → 架构 Agent 生成 Design Spec → 设计确认并冻结规格
→ 真实模型四角色评审（可选，需已冻结规格）
→ 流程画布（DAG 校验与波次） → 锁定工作流版本（SHA256 digest）
→ 创建试运行 → 推进开发/测试节点 → 人工门禁
→ 生成前后端交付物 → 真实启动冒烟 → 启动应用 / 按意见重新生成 / 回退
→ 历史任务与证据回查
```

## 当前架构

```text
agentcode-multiagent-main/
├── p6/                         # P6 单端口服务与集成骨架（Python 标准库）
│   ├── api.py                  # HTTP 路由、鉴权、静态前端托管、SSE 事件流、模型探活
│   ├── store.py                # SQLite WAL 持久化：runs/nodes/events/artifacts/evidence/snapshots/spec_confirmations
│   ├── idea_discussion.py      # 五角色提案→交叉质疑→共识→approve→confirm_design→冻结规格
│   ├── engineering_contract.py # 工程契约校验与验收用例生成
│   ├── intake_parser.py        # 自然语言需求 → 结构化 brief
│   ├── studio_reviews.py       # 四角色真实模型评审、人工决定与收敛检测
│   ├── workflow_trials.py      # 版本冻结、试运行推进、分级判定、人工门禁、版本摘要校验
│   ├── acceptance_suite.py     # 真编译 + pytest 工作区验收（compile-only 明确标注）
│   ├── delivery_builder.py     # 真实模型生成 app.py/index.html + 冒烟 + 版本回退
│   ├── delivery_smoke.py       # 真启动、真打接口、真上传校验
│   ├── delivery_runner.py      # 交付物进程启停与 PID 核验
│   ├── final_workflow.py / product_delivery.py / review_issues.py
│   │                           # 工件 SHA256、缺陷 OPEN→READY→CLOSED 与回归门禁的进阶实现
│   └── readiness.py / verify.py / package_release.py  # 送检检查、自检、洁净发布包
├── frontend/                   # 原生 JS 单文件 Studio（无框架、无打包器）
│   ├── index.html / css/studio.css / js/studio.js
│   ├── js/intake.js            # 需求校验、模板、计划草案与 REQ→AC→DEV→TEST 追溯
│   ├── js/adapter.js / js/flow.js / mock/data.js  # P5 遗留适配与历史控制台
│   └── tests/                  # Node 原生前端测试
├── orchestrator/               # P1–P4 Python 核心
│   ├── core/                   # 任务图、状态机、执行控制、事件、运行记录、版本快照
│   ├── architecture/ / decomposer/ / quality/ / report/
│   └── sandbox/                # ai_client / dev_agent / workspace / verifier / attempts / policy
├── docs/ / wbs/ / engineering-log/  # 课程设计、验收用例、证据模板、过程记录
├── app.js / src/ / tests/      # Node/Express 附加底座（课程定位中非主线）
└── data/ / artifacts/ / release/    # 本地运行数据与产物（gitignore 排除）
```

**状态机与证据**：P1 有独立任务状态机（`PLANNED/WAITING/READY/RUNNING/REVIEW/COMPLETED/FAILED/PAUSED/SKIPPED/CANCELLED`），P6 试运行使用 `READY/RUNNING/PAUSED/WAITING_HUMAN/COMPLETED/REJECTED/FAILED_TEST/FAILED`，动作经 `expected_seq == len(events)` 乐观并发保护。工作流版本以 `sha256(graph)` 冻结 digest；节点 `verification` 与 `gate` 写入试运行记录，`render_trial_log` 输出节点等级与全文未验证范围汇总。

## 快速开始

需要 Python 3.12+ 与 Node.js（Node 测试与附加底座用）。首次运行建议复制 `.env.example` 为本地 `.env` 并填写模型密钥；不配置密钥也能完整走离线确定性演示。

```powershell
# 1) 一键启动 API + 工作台（默认 http://127.0.0.1:3000）
python -m p6 serve --port 3000 --open
# 或双击 scripts\start-demo.bat

# 2) 自检与送检检查
python -m p6 verify
python -m p6 readiness

# 3) 自动化测试
python -m pytest -q
node --test tests/*.test.js frontend/tests/*.test.js

# 4) P1–P4 主线演示（生成 artifacts/reports 与 flowchart）
python -m orchestrator.p4_assignment3_demo
python -m orchestrator.assignment3_demo
python -m orchestrator.demo

# 5) 生成课程发布包（自动排除 .env、数据库与产物）
python -m p6 package
```

工作台九页签：`Agent 讨论生成规格`、`项目输入`、`规格确认`、`真实模型评审`、`流程画布`、`运行工作台`、`历史任务`、`模型与 API`、`执行与历史`。建议第一次按左侧「固定演示主线」顺序体验。

## 测试与送检检查

- 当前自动化规模：**250 项 pytest**（`orchestrator/tests/`、`orchestrator/decomposer/tests/`、`orchestrator/error_memory/tests/`、`p6/tests/`）与 **15 项项目自带 Node 测试**（`tests/`、`frontend/tests/`）。
- 测试层次包括：SQLite 持久化与重开、试运行版本与事件历史、开发异常不伪 PASS、无 workspace 不假绿灯、token 用量入事件、402 配额降级、真启动 GOOD/BROKEN/CRASH 三反例、伪上传与假文件名拒绝、评审错误脱敏与超时重试、送检反过期检查、发布包不含密钥；以及新增的诚实验收分级、人工门禁字段、一次性 challenge、`attach_review` 版本摘要校验与 `compile-only` 标注测试。
- CI（`.github/workflows/ci.yml`）执行 `python -m pytest`、`python -m p6 verify --db data/p6-ci.sqlite3`、`npm ci && npm test`。
- `python -m p6 readiness` 检查 7 项课程送检要求：7 份文档齐全、README 十章节、README 无旧骨架过期口径、工作区无 `.env/.env.local`、`.env.example` 仅占位、四类验证证据通过、浏览器端到端证据通过。当前项目代码与测试已就绪，若仓库尚未补齐 `docs/current-architecture.md`、`docs/quality-standard.md`、`docs/test-report.md`、`docs/submission-checklist.md` 与 `docs/evidence/` 两类 JSON，该命令会按缺失项如实报出。
- 注意：`npm test` 无参数会递归发现 `artifacts/runs/` 下历史 DevAgent 生成工作区中的 `.test.js`；这些是历史运行产物，不属于项目自带测试，验证项目代码时请运行 `node --test tests/*.test.js frontend/tests/*.test.js`。

## 真实模型与离线降级

- 模型配置见 `.env.example`：`LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`，可选 `LLM_MAX_TOKENS` / `LLM_MAX_TOKENS_<ROLE>`；交付物生成另有 `P6_DELIVERY_MAX_TOKENS`（默认 32768）。
- 无密钥时沙箱与 P6 走本地规则/mock，产物确定性、不联网；真实模型按 `AIResponse.usage` 记录 token，评审与试运行记录 `call_id / request_ref / response_ref / usage`，密钥仅末四位可见。
- `api.probe_dev_agent` 启动时探测网关并设置 `RUNTIME_MODEL_STATUS`；`P6_DEV_AGENT_AUTO_FALLBACK=0` 可关闭自动降级。发生 401/402/403/429/5xx 或连接超时时，开发节点发 `DEV_FALLBACK(mode=local-rule)` 并标 `L1`，交付物 `manifest.mode` 标 `local-fallback`；非模型异常写 `DEV_FAILED` 并转 `retry_dev`，不写假绿灯。
- 2026-11-29 已用 `deepseek-chat` 跑通全链路；P4 作业3真实调用记录见 `docs/p4-assignment3.md` 与 `engineering-log/weekly/`。

## 固定演示主线

答辩建议按「真实数据 → 讨论 → 编排 → 执行 → 人工控制 → 证据回查」推进，对应 `docs/p6-demo-script.md` 与 `docs/p6-acceptance-cases.md`：

1. **启动与自检**：`python -m p6 serve --port 3000 --open`，`GET /api/health` 查看状态与模型模式。
2. **讨论生成规格**：在「Agent 讨论生成规格」输入想法（可勾选在线模型），观察五角色提案、交叉质疑与共识；点「确认基线并进入设计」→「确认 Design Spec」，得到已冻结规格。
3. **规格确认与可选评审**：在「规格确认」冻结规格；需要真实模型独立意见时在「真实模型评审」跑四角色评审并做人工 `ACCEPTED/REJECTED` 决定。
4. **流程画布与锁版**：在「项目输入」或载入规格生成 DAG，校验波次后锁定版本（生成 SHA256 digest）。
5. **试运行与人工门禁**：在「运行工作台」创建试运行并一键推进；遇到 `WAITING_HUMAN` 时填写确认人、意见与证据引用后通过/驳回；节点检视器可查看 `verification` 等级与未验证范围，运行时间线记录门禁与重试事件。
6. **交付物与复盘**：试运行完成后生成前后端交付物（真实启动 + 接口冒烟），启动应用查看效果，或按意见重新生成/回退；在「历史任务」按 `trial_id` 回查源码、日志与证据。

## 数据库与交付物

- 本地数据库 `data/p6.sqlite3`（WAL + 外键），主要表：`runs`、`nodes`、`events`、`artifacts`、`evidence`、`snapshots`、`spec_confirmations`、`workflow_versions`、`workflow_trials`、`final_discussions`、`final_project_drafts`、`studio_reviews`；另有进阶模式使用的 `final_runs`。
- 试运行记录含 `version` 快照、`digest`、`events[]`、`nodes{}`；节点可含 `implementation`（mode/notes/files/workspace/usage）、`test_attempts`、`reviews`、`gate` 与 `verification`（level/mode/unverified_scopes）。`render_trial_log` 导出人类可读日志与未验证范围汇总。
- 交付物落盘 `artifacts/deliverables/<trial_id>/`：`app.py`、`index.html`、`README.md`、`manifest.json`、`smoke.json`；`manifest` 记录端口、模式（real/local-fallback）、文件清单与冒烟结果。重新生成先归档到 `versions/vN/`，支持回退。
- 常用接口：

```text
GET  /api/health                                   # 服务状态、模型探活与数据库计数
GET  /api/runs · /api/runs/:id · /api/events        # P1 摄入运行与事件
GET  /api/final/cases · /api/final/discussions      # 讨论案例与历史
POST /api/final/discussions · /approve · /confirm-design · /revise
POST /api/specs/generate · /api/specs/confirm       # 规格生成与冻结
POST /api/studio/intake/parse                       # 自然语言 → 结构化 brief
POST /api/studio/review · /api/studio/reviews/:id/decision
POST /api/studio/workflow-versions                  # 冻结工作流版本
POST /api/studio/workflow-trials                    # 创建试运行
POST /api/studio/workflow-trials/:id/action         # advance/pause/resume/approve/reject/retry_*
POST /api/studio/workflow-trials/:id/node-review    # 节点真实模型评审并附着版本摘要
POST /api/studio/workflow-trials/:id/deliverable[/run|/stop|/regenerate|/rollback]
GET  /api/deliveries · /api/studio/runtime-mode     # 交付物清单与运行模式
```

## 团队分工

按 P1–P6 模块协作，分工基线见 `docs/action-items.md`：

| 模块 | 主要职责 |
| --- | --- |
| P1 | 编排内核、状态机、事件与运行记录、版本快照与执行控制 |
| P2 | 需求分解、任务图与验收条件、DAG 校验 |
| P3 | 质量门禁、规则评分、退回与人工复核 |
| P4 | 沙箱调用、开发 Agent、隔离工作区、验证执行器与尝试台账 |
| P5 | Studio 控制台、流程可视化、证据与时间线展示 |
| P6 | API 与 SQLite 持久化、讨论与评审、试运行与交付物、送检与发布包 |

`docs/team-roles.md` 与 `wbs/` 中 1–6 号分工为第一周历史留档，保留作过程证据，不作为当前运行或演示依据。提交与复核规则见 `docs/action-items.md`（状态只走 `transition_task()`、测试数以实跑为准、每次提交前跑通 `orchestrator.demo`）。

## 已知限制

- 单机本地工作台，面向课程答辩；不含生产级多用户鉴权、限流或分布式调度，`P6_API_TOKEN` 为空时默认放行，且允许 `?token=` 传参。
- 规则规划与本地降级不等于真实 AI 产物验收；`L1` 表示静态/规则或本地补跑，只有真实执行与接口通过才标 `L2`，独立业务验收才标 `L3`，未验证范围在节点 `verification.unverified_scopes` 与试运行日志中明确列出。
- 真实模型用量按调用记录，但当前没有跨运行 token 预算熔断与费用估算；`FinalWorkflow` 的工件 SHA256 与缺陷核销链路已实现，尚未接入默认 API 路由，默认主链为 `WorkflowTrials`。
- P6 的若干历史文档（`docs/p6-acceptance-cases.md` 等）仍带 v0.1.0 骨架口径，送检材料需按 `p6/readiness.py` 补齐与更新；Node/Express 附加底座（`app.js`、`src/`）为空壳契约，不是项目主线。
- 语义与规则检查是有限确定性规则，不替代人工语义复核；浏览器真实交互与跨平台部署需按课程环境另行验证。

## 相关文档

- 流程与架构：`docs/project-flow.md`、`docs/p1-architecture.md`、`docs/p4-assignment3.md`、`docs/frontend-studio.md`
- 验收与演示：`docs/p6-acceptance-cases.md`、`docs/p6-evidence-templates.md`、`docs/p6-demo-script.md`、`docs/action-items.md`
- 作业说明：`docs/p1-assignment3.md`（P1 接口与演示）、`docs/p4-assignment3.md`（P4 交付与验收映射）
