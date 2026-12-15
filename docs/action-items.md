# 各组待修改清单

> 生成日期：2026-11-24 · 基线提交：`dfd42e9`（merge: P5 visual console and report modules）
> 生成方式：逐文件读代码 + 实跑 `python -m pytest -q`（113 passed, 4 subtests）与 `python -m orchestrator.demo`（产出 3 个产物 + `artifacts/reports/report.md` + `flowchart.md`）。
> 口径：分工一律以 **P1 编排内核 / P2 分解 Agent / P3 质量门禁 / P4 沙箱执行 / P5 前端 / P6 骨架底座** 为准；`docs/team-roles.md`、`wbs/` 里的 1~6 号是上一阶段留档，不作为依据。
> 用法：每人只看自己那一节 + 「通用约定」；改完按每条的**验收**自查，再在群里报改动文件和验收命令输出。

---

## 0. 一页速览

| 优先级 | 事项 | 负责人 | 一句话 |
| --- | --- | --- | --- |
| **P0** | 把 P2 分解器接进主链路 | P2（P4 配合改 demo） | demo 里任务图是硬编码的 3 个任务，"一句话需求 → DAG"这一步根本没接 |
| **P0** | 把 P3 真实门禁接进编排循环 | P3（P1 配合） | `demo_review` 桩无条件放行，门禁等于没生效 |
| **P0** | P4 补齐评审所需 evidence 字段 | **P4** | 现在交不出 `criterion_results` / `test_results`，P3 一接就全量退回 |
| **P0** | CI 增加 Python 测试 | P6 | `ci.yml` 只跑 `npm test`，113 项 Python 测试完全没进 CI |
| **P1** | 多 agent 审核讨论（最小版） | P3（P1 加事件、P5 展示） | 全仓库无讨论/投票/共识代码 |
| **P1** | 前端从 mock 切 real 的接口 | P6 | `app.js` 5 条业务路由仍注释，`adapter.js` 默认 mock |
| **P1** | 文档口径与数字修正 | P1 / P5 | 多处仍写"P5 未实现""101 passed" |
| **P2** | 失败路径演示、tests 分类产物 | **P4** | demo 只有 happy path，`escalated` 恒为空 |
| **P2** | 质量面板假数据、Mermaid 前端自拼 | P5 | 页面显示 `APPROVED` 是手写字符串 |

---

## 1. 通用约定（所有人先看）

1. **不要跨目录改文件**。各人的可改范围见第 8 节，跨范围先找负责人确认。
2. **状态只走 `transition_task()`**，任何人不得直接给 `task.status` 赋值。
3. **业务失败必须抛 `SandboxError` 子类**，不得抛裸 `Exception`；裸异常会被降级为 `INTERNAL_ERROR` 并直接转人工。
4. **测试数只有一个真相**：跑 `python -m pytest -q`，不要手抄旧数字。
5. 改完必须让 `python -m orchestrator.demo` 仍能跑通；任何一次提交前都跑一遍。

---

## 2. P1 编排内核

| 编号 | 要改什么 | 落点 | 验收 / 原因 |
| --- | --- | --- | --- |
| P1-A | 给评审加事件类型：`REVIEW_STARTED`、`REVIEW_OPINION`、`REVIEW_CONSENSUS` | `orchestrator/core/events.py:12-19`（现仅 7 种，无任何评审类事件） | 多 agent 讨论要能回放"谁说了什么"，否则报告里只能看到最终结论 |
| P1-B | 契约同步：`data-contracts.md` 补评审会话字段（`reviewer_id`、`opinion`、`consensus`） | `orchestrator/contracts/data-contracts.md`、`orchestrator/contracts/interface-contracts.md` | 契约先行，P3/P5 才能按字段实现，避免各写一套 |
| P1-C | `run_task_graph()` 的 `review` 回调给出正式调用示例（非 demo 桩） | `orchestrator/core/orchestration_loop.py:125-163` + 文档 | 回调能力已有，但没有正式用法说明，导致下游只能用桩 |
| P1-D | 修正过时表述：`docs/skeleton.md` 第 5/8/119/130 行（"101 passed""P4 沙箱 20 项""P5 未实现"） | `docs/skeleton.md`、`docs/project-flow.md:4` | 实测 113 passed；P5-01~P5-16 已有代码。答辩时文档与代码对不上最容易被问 |
| P1-E | 补仓库根 `README.md`（展示入口） | 根目录（当前不存在） | 多份文档写"README 作为展示入口"，实际没有该文件 |
| P1-F | 事件/记录持久化接口留出稳定签名（实现交 P6） | `orchestrator/core/run_records.py`、`events.py` | 现在全在内存，进程结束即丢，报告和 real 模式都依赖它 |

> 不建议做：不要为了"多 agent"去改状态机主链。讨论结束后只产生**一次**状态迁移（`APPROVE` / `REQUEST_CHANGES` / 转人工），六个状态不变。

---

## 3. P2 分解 Agent

| 编号 | 要改什么 | 落点 | 验收 / 原因 |
| --- | --- | --- | --- |
| P2-A | **分解结果补结构化验收条件**：`TaskNode` 目前只有自由文本 `deliverable`，没有 `acceptance_criteria` / `test_ids` | `orchestrator/core/task_graph.py`（`TaskNode` 定义）、`orchestrator/decomposer/decomposer.py:95` | P3 的 `PlannedTask(criteria, requirement_ids, test_ids)` 必须有来源。现在只有 `gate.py:143 plan_from_workflow()` 能吃老的 WorkflowService payload（`task["acceptance_criteria"]`），P2 新链路产不出这个字段，P3 评审永远是"缺少有效验收条件" |
| P2-B | 提示词模板补验收条件字段 | `orchestrator/decomposer/prompts.md`、`model_gateway.py:102`（当前 JSON 模板只有 `deliverable`） | 让模型直接产出可被 P3 消费的验收条件，而不是事后人工补 |
| P2-C | 三项校验输出与 P3 计划评审对齐（重复/未知依赖/成环的结论字段） | `orchestrator/decomposer/decomposer.py`、`spec.py` | 现在两处各有一套校验结论，容易出现"P2 说通过、P3 说不过" |
| **P2-D（P0）** | **把分解器接进主链路**：demo 目前手写 3 个 `TaskNode`，`decompose()` 从未被主链路调用（全仓库仅 `decomposer/demo.py` 自己在用） | `orchestrator/demo.py`（任务图构造处）→ 改为 `parse_confirmed_spec()` + `decompose(spec, gateway)`，取 `result.graph` 喂给 `run_task_graph()` | 验收：`python -m orchestrator.demo` 的任务图来自分解结果而非硬编码；两句不同需求能产出不同 DAG。这是项目"是什么"的核心卖点，缺了它整个演示只是固定剧本 |

> 边界提醒：P2 只负责拆图和给验收标准，**不推进任务状态**。

---

## 4. P3 质量门禁（含多 agent 评审）

| 编号 | 要改什么 | 落点 | 验收 / 原因 |
| --- | --- | --- | --- |
| **P3-A（P0）** | 把真实门禁接进编排循环，替掉 demo 桩 | `orchestrator/demo.py:86-90`（`demo_review` 无条件 `APPROVE`）→ 改为调用 `orchestrator/quality/review.py:25 review_artifact()` | 跑 demo 后 REVIEW 必须经过评分；产物缺失/验收未过时应走 `REQUEST_CHANGES` 或停留在 REVIEW 等人工，而不是直接 COMPLETED |
| P3-B | 补 `reviewer_id` 与意见列表字段（为多评审准备） | `orchestrator/quality/gate.py:28` `Assessment`、`review.py:19` `ArtifactReview` | 现在 `Assessment` 只有一个 `decision/score/scores/issues/trace`，无法表达"三个评审者各说了什么" |
| **P3-C（P1）** | 新增多 agent 审核讨论（最小版） | 新建 `orchestrator/quality/panel.py` | 见第 7 节方案；验收：demo 打印 3 份独立意见 + 1 个最终结论，且落进 `report.md` |
| P3-D | 更新 `docs/p3-quality-gate.md` 口径 | `docs/p3-quality-gate.md` | 文档需说明"计划评审 vs 产物复核"分别在哪一步、由谁触发 |

---

## 5. P4 沙箱执行（本清单重点）

| 编号 | 要改什么 | 落点 | 验收 / 原因 |
| --- | --- | --- | --- |
| **P4-A（P0）** | 返回值补 `criterion_results`、`test_results` 两个字典 | `orchestrator/sandbox/llm_handler.py:288-294`（现只返回 `task_id/artifact/category/generator/bytes`） | P3 的 `ArtifactEvidence` 需要这两个字段。缺它们 → 分数最高 50 < 及格线 85 → **P3 一接上就全量退回**。mock 模式按确定性规则算并标注 `self_check: "mock"`，不要伪装成真评审 |
| **P4-B（P0 配套）** | 生成后按 `task.deliverable` 做一次自检，结果写入 evidence | `orchestrator/sandbox/llm_handler.py`（`execute` 结尾） | 验收：`run_task` 返回的 `result` 能被直接喂给 `review_artifact()` 而不报 `MISSING_CRITERIA` |
| P4-C | 演示失败路径：注入一个抛 `SandboxTimeoutError`（E01）的 handler，展示"第 2 次成功"；再注入 `SandboxSecurityError`（E05）展示转人工 | `orchestrator/demo.py`（`run_smoke_flow(handler=...)` 已预留注入口） | 现在 demo 恒为 `escalated: []`、`attempts: 1`，L01/L02 逻辑有测试但现场看不见。演示时 `retry_backoff_s=0`，否则每次都白等 2 秒（`executor.py:68` 默认 2.0） |
| P4-D | 补 `tests/` 分类产物示例：加一个 `role="tester"` 的任务 | `orchestrator/demo.py` 任务图 | `artifacts/tests/` 至今没被生成过（`llm_handler.py:36` 的 `TEST_ROLES` 分支从未走到），演示"三类产物"时缺一类 |
| P4-E | 文档数字与描述：P4 测试实为 21 项（7+14） | `docs/skeleton.md:130`（写 20 项） | 让数字可复现 |

> 边界提醒：evidence 的"生成"归你，"判定"归 P3。不要在 handler 里自己下 PASS/FAIL 结论，只交事实。
>
> 更新（2026-11-29，作业3）：P4-A / P4-B 的诉求已由新的执行入口 `DevAgentHandler`
> （`orchestrator/sandbox/dev_handler.py`）落地——结果里的 `criterion_results` /
> `test_results` 由验证执行器真实产出，`build_artifact_evidence()` 可直接喂给
> `review_artifact()`。旧的 `LLMHandler` 保留给 `orchestrator.demo` 历史链路，
> 不再作为 P3 的证据来源。详见 `docs/p4-assignment3.md`。

---

## 6. P5 前端

| 编号 | 要改什么 | 落点 | 验收 / 原因 |
| --- | --- | --- | --- |
| **P5-A（P1）** | 质量页数据改接真实门禁结论 | `frontend/mock/data.js:274-296`（`APPROVED`、分数全是手写字符串）、`frontend/js/render.js` `renderQualityPanel` | 现在页面展示的 `APPROVED` / `CHANGES_REQUESTED` 与 `orchestrator/quality/` 无任何连接，被追问会露 |
| P5-B | real 模式联调（依赖 P6 路由） | `frontend/js/adapter.js:17`（`mode='mock'`）、`:28` `fetch(BASE_URL + path)` | 切 `setMode('real')` 后 8 个页面能拉到真实数据并刷新；当前 `/api/task-graph` 等接口不存在，切了会 404 |
| P5-C | Mermaid 改为消费 P1 的 `to_mermaid()` | `frontend/index.html`（当前前端自行遍历 `tasks` 拼依赖边） | 验收：前端不再自己拼边，节点/边与 P1 输出一致（对应 wbs 里的 P5-19） |
| P5-D | 浏览器逐项回归 | `docs/p5-interaction-guide.md` | 状态筛选、DAG 点击高亮跳转、实时刷新、Mermaid 渲染四项各留一条记录（对应 P5-20） |
| P5-E | 统一状态口径 | `wbs/p5-task-table.md` 第 6 节 vs `wbs/p5.md:194-197` | 前者说 P5-13~16 未实现，后者说已实现（mock）。同一仓库两种说法，答辩前必须统一 |

---

## 7. P6 骨架底座

| 编号 | 要改什么 | 落点 | 验收 / 原因 |
| --- | --- | --- | --- |
| **P6-A（P0）** | CI 增加 Python 测试 | `.github/workflows/ci.yml`（现在只有 `npm ci` + `npm test`） | 加 `python -m pytest -q` 一步。否则 P1~P4 的 113 项测试**从未在 CI 跑过**，一次 import 错误就能把主线打挂（历史上已发生过：P3 目录嵌套导致全量导入失败） |
| **P6-B（P1）** | 挂载业务路由，给 P5 提供 real 数据源 | `app.js:19-23`（5 条路由全注释）、`src/routes/*.js`、`src/services/` | 至少提供 `/api/task-graph`、`/api/run-record`、`/api/events`、`/api/node-records` 四个只读接口 |
| P6-C | 事件/运行记录持久化 | `src/db/`（已有 6 张表）、Python 侧需暴露落库入口 | 现在 Python 侧全在内存。持久化是 real 模式与运行报告的前提 |
| P6-D | 根 README 与展示入口 | 根目录（若 P1 不做则由 P6 做，二选一） | 一条命令能起演示，避免答辩现场翻文档 |

---

## 8. 多 agent 审核讨论（新增模块，方案稿）

**现状**：全仓库检索 `讨论 / 会审 / 投票 / 共识 / 辩论 / discuss / debate / vote / consensus / 多 Agent` 零命中。P3 是**单点规则打分**（`review.py:57-64`：产物 20 + 验收 50 + 测试 30，≥85 且无 issue 才 PASS），没有任何第二个评审者、没有多轮交换。项目名虽为 `agentcode-multiagent`，实质是"多角色任务图 + 单点评审"。

**建议落点**：新建 `orchestrator/quality/panel.py`，不改 P1 状态机。

```text
P4 产物(REVIEW) ──► 评审员池（3 个视角，各自产出 Assessment）
                    ├─ 安全评审：复用 llm_handler.scan_security 的关键词表
                    ├─ 规范评审：任务 deliverable 是否覆盖
                    └─ 逻辑评审：验收条件 / 测试是否齐备
                        │
                        ▼
                    converge() 共识收敛
                    任一 Critical → 转人工（对齐 E05 不降级）
                    ≥2/3 通过 且 均分 ≥85 → APPROVE
                    否则 → REQUEST_CHANGES（≤2 轮）
                    退回超限 → MANUAL_REVIEW
```

| 步骤 | 做什么 | 谁 | 验收 |
| --- | --- | --- | --- |
| 1 | 定义 `Reviewer` 协议：`review(evidence, planned) -> Assessment` | P3 | 三个 rule-based 实现可互换，不依赖网络 |
| 2 | 实现 `converge(list[Assessment]) -> ConsensusReview` | P3 | 单元测试覆盖：全通过、2/3 通过、一票否决、退回超限四种组合 |
| 3 | 事件留痕：每位评审员一条 `REVIEW_OPINION` | P1 + P3 | 报告里能看到"谁、什么结论、什么理由" |
| 4 | demo 与报告展示三份意见 + 结论 | P4（demo 调用）+ P5（页面） | `report.md` 新增"评审意见"小节；质量页显示真实数据 |
| 5 | 真实 LLM 版评审员（可选） | P3 | 配置 `LLM_API_KEY` 后走真实模型，无密钥回落规则版 |

**成本估计**：第 1~4 步约 1 人日，可现场演示；第 5 步另计。

---

## 9. 文件改动边界（避免互相踩）

| 目录 / 文件 | 可改的人 | 说明 |
| --- | --- | --- |
| `orchestrator/core/`、`orchestrator/contracts/` | P1 | 其他人只读 |
| `orchestrator/decomposer/` | P2 | 只读 |
| `orchestrator/quality/` | P3 | 只读 |
| `orchestrator/sandbox/` | P4 | 只读 |
| `orchestrator/report/`、`frontend/` | P5 | 只读 |
| `orchestrator/demo.py` | P4 + P5 | **共用文件**：P5 只加调用，P4 只改执行与 handler 注入，改前互相说一声 |
| `app.js`、`src/`、`.github/` | P6 | 只读 |
| `docs/`、`wbs/` | 各模块负责人改自己那节 | 统一口径前先在群里说明 |

---

## 10. 验收命令清单（每次提交前跑）

```bash
# 1. 全量测试（唯一可信的测试数）
python -m pytest -q

# 2. 端到端演示（应产出 3 个产物 + 报告 + 流程图）
python -m orchestrator.demo

# 3. 产物落盘检查
ls artifacts/code artifacts/docs artifacts/tests artifacts/reports

# 4. 前端语法检查（P5）
node --check frontend/js/render.js
node --check frontend/js/adapter.js

# 5. Node 底座（P6）
npm test
```

---

## 11. 验收自评：补完这份清单之后还差什么

### 11.1 技术判据自评

| 判据 | 现在 | 补完清单后 | 说明 |
| --- | --- | --- | --- |
| 一句话需求 → 任务 DAG | ❌ 任务图硬编码在 `demo.py` | ✅ | 靠 P2-D |
| DAG 被真实执行并落盘产物 | ✅ 3 个产物 | ✅ | 已完成 |
| 失败可重试、不可恢复转人工 | ⚠️ 逻辑有，演示看不见 | ✅ | 靠 P4-C |
| 产物质量有真实门禁把关 | ❌ 桩无条件放行 | ✅ | 靠 P3-A + P4-A |
| 多 agent 审核讨论 | ❌ 完全没有 | ⚠️ 看是否排期 | 第 8 节方案，约 1 人日 |
| 页面显示同一次运行的真实数据 | ❌ 全部 mock | ✅ | 靠 P6-B + P5-B |
| 重启后历史仍在 | ❌ 内存态 | ❌ 除非做 P6-C | 若不做，必须在答辩时主动说明 |
| CI 覆盖全部测试 | ⚠️ 只跑 Node | ✅ | 靠 P6-A |
| 文档与代码口径一致 | ❌ 多处不一致 | ✅ | 靠 P1-D / P5-E |

**结论**：补完 P0 + P1 后，**"能跑通、能演示、数据是真的"这一层可以过**；但"重启后历史还在""多 agent 讨论"这两条要看是否排期，属于能被追问的缺口。

### 11.2 答辩现场最可能被问的六个问题

| 问题 | 现在的诚实答案 | 补完后 |
| --- | --- | --- |
| 我随便说一句需求，系统能拆成任务吗？ | 不能，demo 跑的是写死的三个任务 | 能（P2-D），但需说明分解器无密钥时走 mock |
| 某个 agent 超时了会怎样？ | 逻辑有、测试有，但演示里从没触发过 | 能现场演示重试与转人工（P4-C） |
| 产物质量谁保证？ | 有个门禁模块，但没接上，实际是全部放行 | 能（P3-A），需补 evidence（P4-A） |
| 你们的多 agent 体现在哪？ | 只能答"多角色任务分解 + 并行调度"，评审是单点 | 有最小版评审面板（第 8 节），或主动交代边界 |
| 数据存哪？重启还在吗？ | 在内存，进程结束就丢 | 仍会丢，除非做 P6-C —— 建议提前准备说法 |
| 页面上的数据哪来的？ | `frontend/mock/data.js` 手写的 | 来自真实接口（P6-B） |

### 11.3 清单覆盖不到、但验收前必须补的三样

1. **可复现的演示脚本**：现在没有 `README.md`，也没有"第 1 步跑什么、第 2 步看哪个文件"的脚本。答辩时依赖临场记忆，风险很高。
2. **产物证据**：`artifacts/` 被 `.gitignore` 排除，仓库里只有两个历史残留文件。必须现场跑一次并留截图，否则"有产物"这件事无法自证。
3. **真实模型联调证据**：全链路默认 `generator_mode: mock`，产物是确定性骨架模板。若要证明"真的调了大模型"，需配 `LLM_API_KEY` 跑一次并保存输出对比。

### 11.4 一句话回答"补完能验收吗"

**技术上能过内部验收，答辩上还差一层"证据与叙述"**：P0 三条决定系统是不是真跑通，P1 五条决定答辩时会不会被问倒，而 README、截图、真实模型联调这三样不在任何人的任务表里，需要单独指派。

---

## 12. 附录：本次核查发现的"文档与代码不一致"清单

| 文档表述 | 实际 | 建议 |
| --- | --- | --- |
| `docs/skeleton.md:15/119` "101 passed + 4 subtests" | 113 passed + 4 subtests | 改为 113，并注明"以 `pytest -q` 输出为准" |
| `docs/skeleton.md:130` "P4 沙箱 20 项" | 21 项（`test_sandbox_executor.py` 7 + `test_llm_handler.py` 14） | 改为 21 |
| `docs/skeleton.md:78-84`、`docs/project-flow.md:4` "P5 未实现" | `frontend/js/*` 5 个模块 + `orchestrator/report/*` 已落地（前端仍跑 mock） | 改为"页面已落地，数据源仍为 mock" |
| `wbs/p5-task-table.md` 第 6 节 "P5-13~16 未实现" | `wbs/p5.md:194-197` 标为已实现（mock） | 两处统一，建议如实写"已实现但数据为 mock" |
| 多份文档"README 作为展示入口" | 根目录无 `README.md` | 补文件或删除该表述 |
