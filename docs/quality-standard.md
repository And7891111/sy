# 质量标准与验收门禁

> 本项目面向软件工程课程答辩，质量标准优先保证「流程可追溯、证据不伪造、失败如实呈现」，而不是堆砌功能数量。

## 1. 代码与协作约定

- 状态只走 `transition_task()` / `WorkflowTrials.act()`，禁止直接改写最终状态；状态机六个主状态与既定决策见 `engineering-log/decision-log.md` 与 `docs/action-items.md`。
- 业务失败抛 `SandboxError` 子类，不得抛裸 `Exception`（裸异常归 `INTERNAL_ERROR` 并转人工）。
- 测试数量只有一个真相：实跑 `python -m pytest`，不抄旧文档数字。
- 任何提交前必须保持 `python -m orchestrator.demo` 可运行，并在群里报改动文件与验收命令输出。
- 密钥只从 `.env` / 环境变量读取；`.env` 已被 `.gitignore` 排除，`.env.example` 只含占位值，`AIClient.masked()` 仅露末四位；评审错误文案不得泄露 provider 原始响应。

## 2. 分层测试门禁

| 层次 | 命令 | 当前实测 |
| --- | --- | --- |
| Python 全量 | `python -m pytest -p no:cacheprovider -p no:warnings` | 250 passed |
| 项目自带 Node | `node --test tests/*.test.js frontend/tests/*.test.js` | 15 passed / 0 fail |
| P6 自检 | `python -m p6 verify --db data/p6-ci.sqlite3` | ok: true |
| 送检门禁 | `python -m p6 readiness` | 见 `docs/submission-checklist.md` |
| 浏览器端到端 | 工作台页面加载、案例输入、流程图渲染、本地校验 | 见 `docs/evidence/browser-e2e.json` |

CI（`.github/workflows/ci.yml`）依次运行 `python -m pytest`、`python -m p6 verify --db data/p6-ci.sqlite3`、`npm ci` 与 `npm test`。

注意：`npm test` 无参数会递归发现 `artifacts/runs/` 下历史 DevAgent 生成工作区中的 `.test.js`，这些属于历史运行产物，不是项目自带测试；验收项目代码时使用上表 Node 命令。

## 3. 反造假与反例基线

- **不写假绿灯**：`WorkflowTrials.advance` 仅在 `is_dev_fallback_error` 命中（401/402/403/429/5xx、连接/超时）时降级并写 `DEV_FALLBACK(mode=local-rule)`；其他异常写 `DEV_FAILED` 并转 `retry_dev`（`p6/tests/test_workflow_trials.py:149-198`）。无 workspace 的测试节点必须失败，不能写假通过（`:241-253`）。成功节点不重复派发（`:201-238`）。
- **真启动真校验**：`delivery_smoke.py` 真启动候选服务、真打首页与 `/api/config` 与扫描到的 `/api/*`、必要时真上传 1×1 PNG 并回读 `image/*`；`GOOD/BROKEN/CRASH` 三反例与「文本框填文件名冒充上传」被拒均有测试（`p6/tests/test_delivery_smoke.py`）。
- **失败注入可复现**：`acceptance_suite.py` 的 `capacity-defect` 关闭容量限制让「满员拒绝」失败，重试后 `attempt_no==2` 且首次失败证据保留；`p6/review_issues.py` 提供混合缺陷注入与局部修复。
- **人工门禁与证据绑定**：`WAITING_HUMAN` 的 `approve/reject` 记录 `operator/comment/evidence_refs/challenge_id`；`require_gate_challenge` 开启时一次性令牌不可复用；`attach_review` 校验 `version_digest`；评审需 `SUCCEEDED` 且未决策才可人工签收。
- **密钥与发布物隔离**：`p6/readiness.py` 与 `scripts/package_release.py` 拒绝 `.env/.env.local` 与疑似真实密钥随包发布，`.env.example` 仅占位。

## 4. 诚实验收分级（L1 / L2 / L3）

节点 `verification = {level, mode, unverified_scopes}` 由 `p6/workflow_trials.py::classify_node` 依据已有证据判定：

| 等级 | 含义 | 典型条件 |
| --- | --- | --- |
| L1 | 静态/规则 | 本地补跑（`DEV_FALLBACK`）、规划角色登记、无测试文件的 `compile-only` 编译验证 |
| L2 | 真实执行与接口 | 真实 `implementation`（`mode=real`）或 `workspace-compile-pytest` / 内置断言套件通过 |
| L3 | 独立业务验收 | 人工门禁通过且附带 `evidence_refs` |

`unverified_scopes` 明确列出未验证范围；无测试文件时检查项标 `scope="compile-only"`、`verification_level="L1"`，不把「仅编译」包装成测试通过。`render_trial_log` 在每个节点输出 `verification=` 并在 `[SUMMARY]` 输出 `unverified_scopes=` 汇总。

## 5. 演示与送检口径

- 答辩口径遵循 `docs/p6-evidence-templates.md` 四问：哪个版本、哪次运行、哪个页面/接口、证据在哪谁能复现。
- 离线确定性路径与真实模型调用分开登记；真实模型调用证据见 `docs/p4-assignment3.md` 与 `engineering-log/weekly/`，不从离线演示推断真实模型效果。
- 未验证范围必须显式列出：真实 Docker/容器、远端 SSH、付费 CLI、公网 Webhook 未实测；`FinalWorkflow` 进阶链路未接入默认 API；无跨运行 token 预算熔断。
