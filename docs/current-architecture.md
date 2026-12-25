# 当前架构说明

> 口径：本文件描述当前主分支实际运行的 P1–P6 实现，不沿用早期 v0.1.0 骨架描述。入口为 `python -m p6 serve --port 3000`。

## 1. 分层与职责

```text
浏览器 / 答辩演示
   │ 原生 JS（frontend/index.html + js/studio.js，无框架、无打包器）
   ▼
P6 单端口服务（p6/api.py，Python 标准库 ThreadingHTTPServer）
   ├── 讨论生成规格  p6/idea_discussion.py + engineering_contract.py
   ├── 需求输入      p6/intake_parser.py + final_workflow.py(辅助函数)
   ├── 真实模型评审  p6/studio_reviews.py
   ├── 试运行引擎    p6/workflow_trials.py + acceptance_suite.py
   ├── 交付物生成    p6/delivery_builder.py + delivery_smoke.py + delivery_runner.py
   ├── 持久化        p6/store.py（SQLite WAL）
   └── 送检与发布    p6/verify.py + readiness.py + package_release.py
   ▼
P1–P4 Python 主线（orchestrator/）
   ├── core/         任务图、状态机、执行控制、事件、运行记录、版本快照
   ├── architecture/ Design Spec 生命周期
   ├── decomposer/   需求分解与 DAG 生成
   ├── quality/      规则门禁与产物复核
   ├── report/       运行报告与 Mermaid
   └── sandbox/      ai_client / dev_agent / workspace / verifier / attempts / policy
```

设计约束：Python 主线与 P6 共用 `orchestrator/sandbox/ai_client.py` 作为唯一 OpenAI 兼容模型网关；`app.js`、`src/` 的 Node/Express 底座是课程附加契约，不是主线。

## 2. 端到端数据流

1. **项目输入 / 讨论生成规格**：`POST /api/studio/intake/parse` 或 `POST /api/final/discussions`（五角色提案 → 交叉质疑 → 共识 → `approve` 生成 PRD/设计草稿/工程契约 → `confirm_design` 生成 `test_plan` 并冻结规格）。
2. **规格确认与评审**：`POST /api/specs/generate`、`/api/specs/confirm`；可选 `POST /api/studio/review`（四角色真实模型评审）与 `/api/studio/reviews/:id/decision`（人工 `ACCEPTED/REJECTED`）。
3. **流程画布与锁版**：前端 `intake.buildPlan` 生成 DAG（含 `REQ-BASE → REVIEW-REQ → ARC-01 → PM-01 → QA-PRE → DEV-xxx/TEST-xxx → QA-FINAL → RELEASE → OBS-01`）；`POST /api/studio/workflow-versions` 以 `sha256(encode(graph))` 冻结版本并递增 `revision`。
4. **试运行推进**：`POST /api/studio/workflow-trials` 创建 `READY` 记录；`POST .../action` 以 `expected_seq == len(events)` 乐观并发推进 `advance/pause/resume/approve/reject/retry_test/retry_dev`。开发节点在 `P6_DEV_AGENT=1` 时调用真实 `DevAgent.implement` 生成隔离工作区；测试节点对工作区真跑 `compileall` 与 `pytest`，或跑内置 `campus-registration` 验收断言。
5. **人工门禁与诚实验收分级**：`role=="reviewer"` 节点触发 `WAITING_HUMAN` 与 `HUMAN_GATE` 事件（附一次性 `challenge_id`）；`approve/reject` 可带 `operator/comment/evidence_refs/challenge_id`，写入节点 `gate` 与事件。节点 `verification` 记录 `level`（L1/L2/L3）、`mode`（real/local-rule/human）与 `unverified_scopes`；`render_trial_log` 输出全文未验证范围汇总。
6. **可运行交付物**：试运行 `COMPLETED` 后 `POST .../deliverable` 由真实模型生成 `app.py`、`index.html`、`README.md`，注入 CORS/自动端口/文件回退兼容层，`delivery_smoke` 真启动、真打接口、必要时真传 1×1 PNG 并回读校验；两次冒烟失败直接报错不予交付。`POST .../deliverable/run` 启动应用，`/regenerate` 与 `/rollback` 支持版本回退。

## 3. 状态机与并发

- P1 任务状态：`PLANNED / WAITING / READY / RUNNING / REVIEW / COMPLETED / FAILED / PAUSED / SKIPPED / CANCELLED`，转换集中在 `orchestrator/core/state_machine.py`；`docs/action-items.md` 约定「不要为了多 agent 改状态机主链，讨论结束只产生一次状态迁移」。
- P6 试运行状态：`READY / RUNNING / PAUSED / WAITING_HUMAN / COMPLETED / REJECTED / FAILED_TEST / FAILED`；节点状态 `PENDING / PASSED / REJECTED / FAILED / WAITING_HUMAN`。
- 讨论状态：`PROPOSING → CRITIQUING → SYNTHESIZING → AWAITING_APPROVAL → DESIGN_REVIEW → APPROVED`，异常或重启中间态标 `FAILED`。
- 并发控制：`P6Store` 使用 `threading.RLock` 与规范化 JSON；`WorkflowTrials` 每次新建 SQLite 连接并使用 `BEGIN IMMEDIATE`；`expected_seq` 防止陈旧请求覆盖；`attach_review` 校验 `trial_id/version_id/node_id/version_digest` 并按 `review_id` 幂等去重。

## 4. 持久化与产物

`data/p6.sqlite3`（WAL + 外键）包含 `runs`、`nodes`、`events`、`artifacts`、`evidence`、`snapshots`、`spec_confirmations`、`workflow_versions`、`workflow_trials`、`final_discussions`、`final_project_drafts`、`studio_reviews`（进阶模式另有 `final_runs`）。

运行产物位于 `artifacts/`（已在 `.gitignore` 排除）：`artifacts/runs/` 保存隔离工作区与尝试台账，`artifacts/reports/` 保存 P1/P4 摘要，`artifacts/deliverables/<trial_id>/` 保存可运行交付物与 `manifest.json`、`smoke.json` 及历史版本 `versions/vN/`。`.env`、数据库、artifacts、release 均不随发布包提交。

## 5. 进阶模式（已实现、未接入默认路由）

`p6/final_workflow.py`、`p6/product_delivery.py`、`p6/review_issues.py` 实现了工件逐文件 SHA256、缺陷 `OPEN → READY → CLOSED` 闭环、未核销禁止签收、局部修复与回归、交付 ZIP 内 `verification.json`；`p6/api.py` 当前仅使用其 `build_spec/preview/generate_spec_from_brief`，默认主链仍为 `WorkflowTrials`。

## 6. 诚实边界与未验证范围

- `L1` 表示静态/规则或本地补跑，不等于真实软件验收；`L2` 表示真实执行与接口通过；`L3` 表示独立业务验收。未验证范围写入节点 `verification.unverified_scopes`、无测试文件检查项 `compile-only` 标注与试运行日志 SUMMARY。
- `FinalWorkflow` 进阶链路无默认 API 路由；无跨运行 token 预算熔断；单机本地部署，无生产级鉴权与限流；Node/Express 附加底座为空壳契约。
