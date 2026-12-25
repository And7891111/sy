# 测试报告

> 生成依据：本地真实执行结果，机器可读证据见 `docs/evidence/verification.json` 与 `docs/evidence/browser-e2e.json`。

## 1. 总览

| 验证项 | 命令 | 结果 |
| --- | --- | --- |
| Python 全量测试 | `python -m pytest -p no:cacheprovider -p no:warnings` | **253 passed**，退出码 0 |
| 项目自带 Node 测试 | `node --test tests/*.test.js frontend/tests/*.test.js` | **15 passed / 0 fail**，退出码 0 |
| P6 自检 | `python -m p6 verify --db data/p6-ci.sqlite3` | **ok: true**，`runs=1 / nodes=5 / events=10 / artifacts=5 / evidence=2` |
| 浏览器端到端 | 打开 `http://127.0.0.1:3000/`，载入案例 → 生成规划 → 预览流程图 → 本地校验 | **ok: true**，四项检查全过 |
| 送检门禁 | `python -m p6 readiness` | 见 `docs/submission-checklist.md` |

## 2. 测试分布

- `orchestrator/tests/` + `orchestrator/decomposer/tests/` + `orchestrator/error_memory/tests/`：P1 状态机、任务图、事件、执行控制、版本快照、P2 分解、P3 质量门禁、P4 沙箱调用/工作区/验证器/尝试台账、报告与 Mermaid 导出。
- `p6/tests/`：SQLite 持久化与重开、demo 摄入、spec confirm 幂等、讨论与评审、试运行版本与事件历史、开发异常不伪 PASS、无 workspace 不假绿灯、token 用量入事件、402 配额降级、交付物真启动冒烟三反例、伪上传拒绝、版本回退、送检与发布包、诚实验收分级与人工门禁字段（7 项新增用例）。
- `tests/`、`frontend/tests/`：Node/Express 附加底座契约与前端需求校验/模板/追溯/流程画布校验。

## 3. 关键反例与回归

- `p6/tests/test_workflow_trials.py`：环路禁锁、402 配额错误降级标 `L1/local-rule`、开发异常不伪 PASS、无 workspace 不假绿灯、成功节点只派发一次、token 用量入事件、日志基于真实事件。
- `p6/tests/test_delivery_smoke.py`：GOOD/BROKEN/CRASH 三反例、假文件名冒充上传被拒、真上传与回读、远程图片 opt-in 门禁。
- `p6/tests/test_verification_levels.py`：降级 L1 标注、真实开发+workspace pytest L2、人工门禁 L2/L3 与 `operator/comment/evidence_refs`、一次性 challenge 强制与防复用、非法 `evidence_refs` 拒绝、`attach_review` 版本摘要校验、`compile-only` 标注与日志未验证范围汇总。
- `p6/tests/test_studio_reviews.py`：错误脱敏（不含 provider 原始响应）、无密钥/非法角色阻断、超时重试与耗尽、决策不可重复、收敛检测。
- `p6/tests/test_readiness.py` / `test_package_release.py`：送检反过期门禁与发布包排除密钥/数据库/产物。

## 4. 真实模型调用记录

- 2026-11-29 使用 `deepseek-chat` 跑通 P4 作业3全链路（五角色 + PM 共用调用 → 开发 Agent 讨论评估 → 隔离工作区 → 验证执行器 → 首次失败被 P3 退回 → 重试通过），详见 `docs/p4-assignment3.md` 与 `engineering-log/weekly/2026-11-29.md`。
- P6 讨论、评审与试运行记录保存 `call_id / request_ref / response_ref / usage / model / duration_ms`，但当前未形成跨运行费用估算或预算熔断（见「已知限制」）。

## 5. 已知测量边界

- `npm test` 无参数会递归发现 `artifacts/runs/` 下历史 DevAgent 生成工作区中的 `.test.js`（含一份 2026-12-22 的失败断言）；这些是历史运行产物，不属于项目自带测试。
- 浏览器端到端验证走离线规则路径（页面明确标注「已生成规划草案（规则模板，未调用 AI）」），不据此推断真实模型效果。
- 真实 Docker/容器、远端 SSH、付费 CLI、公网 Webhook 与跨平台部署未实测；`FinalWorkflow` 工件哈希与缺陷核销链路已实现但未接入默认 API 路由。
