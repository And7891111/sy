# P3 — 课堂作业 3：质量闸门与独立测试质量 Agent

基线：2026-11-29 下载的 main（P1/P2 已更新），保留原有 gate.py / review.py。
新增文件不覆盖其他同学的代码，可独立提交到自己的分支。

## 职责及集成顺序

| 阶段 | 输入 | P3 输出 | 下一步 |
| --- | --- | --- | --- |
| 需求讨论 | P2 候选需求 | 正常、边界、异常验收建议、澄清问题 | P2 修订及人工冻结 |
| 需求基线 | P2 PrdPackage | 需求/验收编号、完整性、来源检查 | P1 架构 / P2 规划 |
| 执行前 | P2 PlanningResult（正式 WBS、TaskGraph、追溯矩阵） | 结构校验、覆盖校验、角色能力检查、P1 调度试运行 | 通过才返回可执行图；否则退回 |
| 执行后 | P4 SandboxExecutor + P1 RunRecorder 的最新 NodeRunRecord | PASS / RETURN_TO_P4 / MANUAL_REVIEW | P1 状态机批准、返工或等待人 |
| 复盘 | run_id、task_id、attempt_no | 持久化 JSON 记录、原因、分数、证据摘要、事件 | P5 展示 / P6 验收 |

## 快速验收

在项目根目录运行：

```powershell
python -m unittest orchestrator.tests.test_p3_latest orchestrator.tests.test_quality_gate -v
python -m orchestrator.quality.p3_demo "校园图书预约系统"
python -m orchestrator.quality.p3_demo "小红书内容社区"
```

Demo 仅进行需求基线与规划门禁，输出 Mermaid、试运行结果和评审历史；不声称生成了可用软件。
不传 --real 时 P2 使用确定性模拟路由。配置现有后端的 LLM_API_KEY、LLM_BASE_URL、LLM_MODEL 后，传 --real 可让 P2 使用真实网关（产品提案生成仍由 P2 的 proposal_generator 决定）。不要把密钥放到 Git 或浏览器。

独立 QA 的模型接口：调用 `propose_acceptances(requirements, OpenAICompatGateway())`。
requirements 为 {需求编号: 需求描述}。只生成建议，不自动声称验收通过；不修改 P2 正式 PRD。
真实网关未在本次环境中调用，测试通过注入替身验证协议。

## P1 / P2 对接

```python
from orchestrator.quality.service import QualityHistory, QualityService, plan_from_p2
from orchestrator.core.events import EventJournal

journal = EventJournal()  # 实际运行复用 P1 的 journal
quality = QualityService(QualityHistory("quality.sqlite"), journal)
quality.requirements(run_id, prd)
graph = quality.preflight(run_id, prd, planning, roles=enabled_roles)
if graph is None:
    # 读取 quality.history.list(run_id)[-1]，退回 P2 或转人工。
    # 修订后 attempt=2；更换冻结 PRD 需新 run_id。
    ...
else:
    plan = plan_from_p2(prd, planning)
    # 仅此处把 graph 交给原 P1 ExecutionController。
```

P4 执行器拥有实际尝试记录，P1 和 P4 使用同一 recorder、journal。
调用 SandboxExecutor 时由它记录起止，控制器不能再次 record_attempts=True 重复计数。
P1 的 review 回调：

```python
result = quality.artifact(
    run_id, task, plan.metadata[task.task_id], recorder,
    artifact_root="artifacts",
    criterion_results=criterion_results,
    test_results=test_results,
    verifier="trusted-test-runner",
)
return result.task
```

criterion_results / test_results 对应 P2 原始验收描述/测试编号，必须由可信独立验证者提交，而不是浏览器或生成模型自报。P4 当前 LLMHandler 只生成文件，尚无实际业务测试结果；未提供证据时拒绝放行，mock 产物即使传 True 也拒绝放行。P3 不自动执行模型生成的程序。
证据文件限定在 artifacts 根目录内、检查非空并记录 SHA-256。每次尝试单独保存；RUN+TASK+ATTEMPT 重复评审拒绝，更新需求/任务绑定需要重新评审。人工最终批准由 P1 控制接口处理，历史不覆盖。
若 P1 也设返工上限，应让 P1 的上限大于 P3 允许退回次数，以便最后一次 P3 返回 MANUAL_REVIEW；原 P1 控制器自己的上限也可更早停止。

## P5 / P6 接口

- `quality.history.list(run_id)`：可直接 JSON 序列化，按评审顺序返回，用于节点详情、失败复盘、评分卡和证据索引。
- P1 现有 REVIEW_STARTED / REVIEW_OPINION / REVIEW_CONSENSUS 事件：session_id、stage、attempt_no、reviewer_id、assessment/consensus。
- P5/P6 尚需将上述读取和可信测试结果接入实际 HTTP 服务、页面和部署；此提交不修改他们负责的模块。
- 已有 P1 assignment3_demo 使用旧兼容门禁和演示证据，保留不改；新的 P3 demo 和测试展示严格门禁路径。
- SQLite 历史是本地持久化原型，不是生产级权限控制/防篡改审计；部署时由 P6 接入统一持久化与权限。

## 提交内容

- orchestrator/quality/service.py：基线审查、WBS 闸门、试运行、产物证据评审、历史。
- orchestrator/quality/agent.py：独立质量角色的共享 API 适配。
- orchestrator/quality/p3_demo.py：通用需求输入及规划门禁演示。
- orchestrator/tests/test_p3_latest.py：与真实 P1/P2/P4 Python 接口联调。
- docs/p3-assignment3-latest.md：本说明。

验证：6 项新增测试和 10 项原 P3 测试通过；真实外部 API 未调用。联调采用 P2 模拟规划与明确标记的测试夹具，非真实项目的功能验收。
