# P5 任务分解（前端可视化）

> 本次分工规划，非历史留档。分工口径以 P1~P6 为准；项目主线为 Python，Node 骨架是 P6 附加可选底座。P5 只依赖 P1 契约包，Day2 启动，不等 P2/P3/P4。
> 规划依据：分工表「P5 前端可视化工程师」+ `docs/skeleton.md` 7.2 任务 A/B。

## 1. 职责与边界

- 负责：控制台全部页面（项目、需求录入、规格确认、任务看板、任务图视图、日志、测试与追踪）、实时状态渲染、模拟数据独立跑通主链路、动态流程图与运行报告。
- 文件落点：`frontend/`（页面与适配层）、`orchestrator/report/`（任务 A/B）、`docs/p5-interaction-guide.md`（交互说明）。
- 不负责：不改 `orchestrator/contracts/`、`orchestrator/core/`（P1）；不改 `orchestrator/decomposer/`（P2）、质量门禁（P3）、`orchestrator/sandbox/`（P4）；不改 `app.js`、`src/`、`tests/`（P6 底座）；不移动 `wbs/`、`engineering-log/` 的历史留档。

## 2. 任务表

| 编号 | 工作项 | 交付物 | 依赖 | 验收 |
| --- | --- | --- | --- | --- |
| P5-01 | 读契约并冻结展示字段映射 | 展示字段清单（随适配层交付，含 `task_id`/`title`/`role`/`status`/`dependencies`/`priority`、`RuntimeEvent`、`NodeRunRecord`） | P1 契约已冻结 | 不依赖任何未公开内部字段，状态名与 `state-machine.md` 一致 |
| P5-02 | 页面骨架与导航 | `frontend/index.html` 改造 + 七页静态结构（项目、需求录入、规格确认、任务看板、任务图、日志、测试与追踪） | P5-01 | 七个页面可从导航进入，无 JS 报错 |
| P5-03 | 模拟数据层 | `frontend/mock/data.js`：按契约造 TaskGraph、RunRecord、RuntimeEvent 样例 | P5-01 | 无后端时七页均有数据，主链路可点击走完 |
| P5-04 | 接口适配层 | `frontend/js/adapter.js`：统一请求封装 + mock/real 开关 | P5-03 | 切真实接口只改本文件，不动页面代码 |
| P5-05 | 任务图视图 | `frontend/js/dag.js`：按 `tasks` + `dependencies` 渲染 DAG，节点按状态着色 | P5-03、P5-04 | 图节点与边跟分解结果一致，无环展示、依赖箭头可读 |
| P5-06 | 状态与日志页 | `frontend/js/status.js`、`frontend/js/logs.js`：状态迁移视图、事件时间线、节点尝试记录 | P5-03 | 状态枚举与迁移表一致；事件按 `sequence` 连续展示 |
| P5-07 | 实时刷新通道 | `frontend/js/realtime.js`：轮询/SSE 封装，状态变更自动重绘 | P5-04、P5-06 | 后端状态变化后页面 5 秒内更新，可关闭 |
| P5-08 | 交互说明 | `docs/p5-interaction-guide.md`：操作流程、mock/real 切换步骤 | P5-02～P5-07 | 按文档可由他人独立复现演示 |
| P5-09 | 任务 A：动态流程图 | `orchestrator/report/flowchart.py` | P1 在 `task_graph.py` 加 `to_mermaid()` | demo 产出 mermaid 流程图到 `artifacts/`，含节点与依赖箭头 |
| P5-10 | 任务 B：运行报告 | `orchestrator/report/run_report.py` | 已就绪的 `EventJournal.list_for_run()` + `RunRecorder` | demo 产出 Markdown/JSON 到 `artifacts/reports/`，含状态与事件时间线 |
| P5-11 | demo 接入 | `orchestrator/demo.py` 增加任务 A/B 两处调用并打印产物路径 | P5-09、P5-10 | 一条 `python -m orchestrator.demo` 同时产出流程图与报告 |
| P5-12 | 自测与验收记录 | 前端截图/演示记录 + `orchestrator/tests/test_report.py` | P5-08、P5-11 | 三条验收判据逐条有证据 |
| P5-31 | 实现体验设计 Agent，输出用户路径、页面状态、交互反馈和异常处理建议 | 体验设计 Agent（用户路径、页面状态、交互反馈、异常处理建议四类产品） | P1 状态枚举与事件契约；P2 已确认 PRD / 需求基线（用户路径来源） | 四类输出可映射到在线工作台页面并用于演示；来源：`SE-Workflow-Assignment-3.docx` 三 详细分工 → P5 第 1 条、交付物条 |
| P5-32 | 需求与规格页支持填写或导入规格，展示五角色提案、分歧和人工确认结果 | 规格填写/导入入口 + 五角色提案、分歧、人工确认结果展示区 | P2 需求讨论、规格确认与任务图生成接口；已确认 PRD / 需求基线 | 可从网页填写或导入规格，并查看五角色提案、分歧与人工确认结果；来源：`SE-Workflow-Assignment-3.docx` 三 详细分工 → P5 第 2 条 |
| P5-33 | 设计评审与编排页：展示 Design Spec 签收、WBS 与依赖图，支持节点编辑、变更影响、校验、试运行和版本锁定 | 设计评审与编排页（签收展示、WBS/依赖图展示、节点编辑、影响分析、校验、试运行、版本锁定入口） | P1 Design Spec 签收/版本锁定与执行控制接口、影响分析与校验能力；P2 WBS 与依赖图；P3 校验与门禁结论 | 页面展示 Design Spec 签收、WBS 与依赖图；节点编辑、变更影响、校验、试运行、版本锁定可用；来源：`SE-Workflow-Assignment-3.docx` 三 详细分工 → P5 第 3 条；五 对标功能清单 → 编排设计；四 模块交接与全组验收 → 答辩验收场景「可定制性」 |
| P5-34 | 实时执行台与版本审计页：接入后端事件流，展示进度、产物、日志，提供暂停、重试、审批、回退和证据检索 | 实时执行台与版本审计页（进度/产物/日志视图、暂停/重试/审批/回退入口、证据检索） | P1 暂停/继续/重试/审批/检查点恢复接口与后端事件流；P3 证据引用；P4 执行状态、产物与日志 | 可实时查看进度、产物、日志；暂停、重试、审批、回退与证据检索可操作；来源：`SE-Workflow-Assignment-3.docx` 三 详细分工 → P5 第 4 条；五 对标功能清单 → 版本与审计；四 模块交接与全组验收 → 答辩验收场景「人工控制」 |
| P5-35 | 页面贯穿共同标识：运行 ID、模板版本、规格版本、节点 ID 和尝试编号；记录时间、事件类型、状态和证据引用；人工操作另记操作者及结果 | 全页共享标识栏与人工操作信息展示 | P1 共享标识与操作事件（含 `operator` / `operation_result`）；P3 证据引用；P4 尝试编号 | 各视图可按运行 ID、模板版本、规格版本、节点 ID、尝试编号定位；人工操作可查操作者及结果；来源：`SE-Workflow-Assignment-3.docx` 四 模块交接与全组验收 → 共同标识、交接表「P3 → P1、P5」 |
| P5-36 | 双规格对比展示：同一模板分别跑聊天与内容社区两份规格，对比需求、WBS 和产物 | 双规格切换与需求/WBS/产物对比视图 | P2 两份可复现示例规格、需求基线与 WBS；P1 同一模板下的两次运行 | 对比需求、WBS 和产物，确认结果随规格变化；来源：`SE-Workflow-Assignment-3.docx` 四 模块交接与全组验收 → 答辩验收场景「通用性」；三 详细分工 → P2 交付物条 |
| P5-37 | 可观测与复盘场景前端支撑：首次失败可打开依赖图、日志和证据；人工处理后重试，历史回查两次尝试和最终门禁结论 | 失败节点原因展示、证据跳转与历史双尝试回查视图 | P1 依赖图/事件/检查点恢复；P3 门禁结论与证据引用；P4 首次失败与重试记录 | 点失败节点能看到原因，重试后能看到新增尝试，历史页可查回同一次运行；来源：`SE-Workflow-Assignment-3.docx` 四 模块交接与全组验收 → 答辩验收场景「可观测与复盘」；三 详细分工 → P5 验收方式 |
| P5-38 | 后续增强展示：运行中插入修正节点、模型与工具池管理、Token 与费用统计的展示位 | 修正节点、模型/工具池、Token 与费用统计展示 | P1 运行图修正与调度；P4 执行配置与计量数据；P6 在线验证 | 基础链路通过后展示上述三类信息；来源：`SE-Workflow-Assignment-3.docx` 五 对标功能清单 → 首轮联调与后续增强 |

> P5-09 的 `to_mermaid()` 需向 P1 提需求，不自行修改 P1 文件；P1 未交付前先按 `TaskGraph.tasks` 在前端侧完成展示（P5-05）。

## 3. 排期与里程碑

| 时间 | 产出 | 里程碑 |
| --- | --- | --- |
| Day1 | 读契约、画页面草图（预研，不计交付） | — |
| Day2—Day3 | P5-01～P5-07、P5-09～P5-11 完整交付 | M1—M2 |
| Day4 | 确认任务图与门禁结论的展示口径 | M3 |
| Day5 | 确认日志字段，准备接口切换清单 | M3 |
| Day6—Day7 | P5-08、P5-12；接口切换、缺陷修复、演示数据 | M4 |

P5 与 P2→P3→P4 串行链并行，不被业务链阻塞；Day4/Day5 的口径确认属于并行等待，不是空闲。

## 4. 依赖与衔接

- 启动前置：P1 契约包（已冻结）；P5 不接 P2/P3/P4 的交付作为启动条件。
- 数据接口：前端只读 `ScheduleResult`、状态、阻塞原因、事件和运行记录；不复制 P1 状态迁移规则。
- 联调顺序：先用 mock 跑通七页主链路 → 接口适配层切真实接口 → 与 P6 核对路由字段 → 交付 P6 集成。
- 换序约束：若需按 P3 门禁结论调整展示，须在当天例会确认并记录。

## 5. 验收清单（逐条对齐分工表）

1. 无后端时主链路可完整演示：需求录入 → 规格确认 → 分解 → 任务图 → 执行 → 日志与结果。
2. 切换真实接口只改适配层（`frontend/js/adapter.js`），页面与数据渲染代码不改。
3. 任务图与分解结果一致：节点编号、标题、依赖边、状态颜色均来自 TaskGraph 契约字段。
4. 运行 `python -m orchestrator.demo` 能产出 mermaid 流程图与运行报告（任务 A/B）。
5. `docs/p5-interaction-guide.md` 可支撑他人按步骤复现演示。
6. 从网页录入想法、确认规格并启动执行；点失败节点能看到原因，重试后能看到新增尝试，历史页可查回同一次运行。（来源：`SE-Workflow-Assignment-3.docx` 三 详细分工 → P5 验收方式）
7. 需求与规格页支持填写或导入规格，并展示五角色提案、分歧与人工确认结果。（来源：`SE-Workflow-Assignment-3.docx` 三 详细分工 → P5 第 2 条）
8. 设计评审与编排页展示 Design Spec 签收、WBS 与依赖图，并支持节点编辑、变更影响、校验、试运行和版本锁定。（来源：`SE-Workflow-Assignment-3.docx` 三 详细分工 → P5 第 3 条；五 对标功能清单 → 编排设计）
9. 实时执行台与版本审计页接入事件流，展示进度、产物、日志，提供暂停、重试、审批、回退和证据检索。（来源：`SE-Workflow-Assignment-3.docx` 三 详细分工 → P5 第 4 条；五 对标功能清单 → 版本与审计）
10. 页面贯穿运行 ID、模板版本、规格版本、节点 ID 和尝试编号；记录时间、事件类型、状态和证据引用；人工操作另记操作者及结果。（来源：`SE-Workflow-Assignment-3.docx` 四 模块交接与全组验收 → 共同标识）
11. 通用性：同一模板分别跑聊天与内容社区两份规格，对比需求、WBS 和产物，确认结果随规格变化。（来源：`SE-Workflow-Assignment-3.docx` 四 模块交接与全组验收 → 答辩验收场景「通用性」）
12. 可定制性：固定规格新增评审节点可查看下游影响；错误依赖被校验阻止启动；修复后试运行、锁版并上线执行；旧运行仍可回查。（来源：`SE-Workflow-Assignment-3.docx` 四 模块交接与全组验收 → 答辩验收场景「可定制性」）
13. 可观测与复盘：首次失败可打开依赖图、日志和证据；人工处理后重试，历史可回查两次尝试和最终门禁结论。（来源：`SE-Workflow-Assignment-3.docx` 四 模块交接与全组验收 → 答辩验收场景「可观测与复盘」）
14. 人工控制：暂停后核对新节点未派发，继续后恢复调度；人工审批、检查点恢复和搜索证据跳回原运行可查。（来源：`SE-Workflow-Assignment-3.docx` 四 模块交接与全组验收 → 答辩验收场景「人工控制」）

## 6. 本周 P5 完成情况与待办（2026-11-24 核查）

> 依据：`action-items.md` 第 6 节（P5-A~P5-E）、第 8 节步骤 4、第 11 节附录；核查对象为工作区仓库的 `frontend/`、`orchestrator/report/`、`orchestrator/quality/`、`orchestrator/demo.py`、`app.js`、`docs/p5-interaction-guide.md`、`wbs/p5.md` 与本文件。
> 口径统一：`wbs/p5.md` 已将 P5-13~P5-16 记为“已实现（mock）”，本文件同步改为“已有页面实现，真实数据/口径未打通”，不再写“未实现”。未完成指**真实门禁数据、real 路由、浏览器回归、报告证据**未完成，不是页面骨架未完成。
> 改动边界：本次只更新本文件；下列落点是后续 P5 可改范围，P3/P4/P6 的事项只列为协作依赖，不代改其文件。

### 6.1 本周事项状态

| 本周编号 | 旧编号 | 状态 | 已完成部分 | 未完成 / 剩余部分 |
| --- | --- | --- | --- | --- |
| P5-A | P5-13、P5-21 | 部分完成 | `frontend/js/render.js:567-655` 已有门禁结论、评分维度、需求→任务→测试→评审结论表；`adapter.getQualityResult()` 已留 real 入口 | `frontend/mock/data.js:274-310、331-376` 中 `PASS`、92 分、`APPROVED`、`CHANGES_REQUESTED` 均为硬编码；`orchestrator/demo.py:86-90` 仍为无条件 `APPROVE` 桩；`orchestrator/quality/` 与页面无运行期连接；仓库无 `orchestrator/quality/panel.py`；`report.md` 无质量结论/评审意见小节 |
| P5-B | P5-17 | 部分完成，被 P6 阻塞 | `frontend/js/adapter.js` 已有 mock/real 切换、`fetch` 封装、`{code,data}` 解包和 11 条 `REAL_ROUTES` 占位 | `app.js:18-23` 五条业务路由全部注释；`/api/events`、`/api/node-records`、`/api/mermaid-source` 等未提供；action-items 示例路由 `/api/task-graph`、`/api/run-record` 与适配层现用 `/api/dag`、`/api/run` 尚未对齐；八页 real 模式未联调 |
| P5-C | P5-19 | 前端完成，real 待联调 | `frontend/index.html:150-182` 已通过 `P5Adapter.getMermaidSource()` 消费源码，不再自行遍历 `tasks` 拼边；P1 `TaskGraph.to_mermaid()` 与 `orchestrator/report/flowchart.py:39` 已就绪 | mock 下源码仍写死在 `frontend/mock/data.js`；real 所需 `/api/mermaid-source` 未挂载；前端渲染结果与 P1 输出的一致性未在 real 模式验证 |
| P5-D | P5-20 | 未做 | 仅有 `frontend/tests/p5-interaction.test.js` 的 Node 静态/单元测试 | 无真实浏览器逐项记录；状态筛选、DAG 点击高亮与跳转、实时刷新、Mermaid 渲染四项均缺浏览器证据 |
| P5-E | 状态口径 | 本次已处理 | 本文件已按代码统一 P5-13~P5-16 状态；`wbs/p5.md:194-202` 与 `docs/p5-interaction-guide.md` 口径一致 | 本文件无剩余动作；如后续获准编辑其他文档，再按同一口径检查即可 |

### 6.2 待办任务

| 优先级 | 编号 | 要做的部分 | 落点（P5 可改范围） | 协作依赖 | 验收 |
| --- | --- | --- | --- | --- | --- |
| P1 | P5-A1 / P5-13、P5-21 | 质量页接真实门禁结论：按 P3 的 `Assessment` / `ArtifactReview` 映射 `decision`、`score`、`scores`、`issues`、`trace`；`PASS → APPROVED`、`RETURN_TO_P4 → CHANGES_REQUESTED`、`MANUAL_REVIEW → MANUAL_REVIEW`；mock 页面明确标注“mock 数据”，不得把手写结论当真值 | `frontend/js/adapter.js`、`frontend/js/render.js`、`frontend/mock/data.js` | P3 提供稳定字段与口径；P6 挂载 `/api/review`、`/api/score`、`/api/quality-trace-matrix` 或确认后的等价路由 | 切 real 后页面结论、分数、追踪矩阵与 P3 输出一致；代码中不再把 `APPROVED`/`CHANGES_REQUESTED` 硬编码为业务结果；`node --check frontend/js/adapter.js`、`node --check frontend/js/render.js` 通过 |
| P1 | P5-A2 / P5-13、第 8 节步骤 4 | 运行报告补质量结论与评审意见：新增“质量门禁/评审意见”小节，展示 3 份独立意见和 1 个最终结论；demo 只增加调用，不替 P3 造评审结果 | `orchestrator/report/run_report.py`、`orchestrator/demo.py`（仅加调用） | P3 交付 `panel.py` 与共识结果；P4 交付可喂给评审的 evidence | `python -m orchestrator.demo` 打印并产出 `artifacts/reports/report.md`，其中含真实门禁结论与评审意见；`python -m pytest orchestrator/tests/test_report.py -q` 通过 |
| P1 | P5-B / P5-17 | real 模式联调：与 P6 对齐路由命名（适配层现用 `/dag`、`/run`，action-items 示例为 `/task-graph`、`/run-record`），统一后只改 `adapter.js`；逐页验证任务图、运行记录、事件、节点记录、质量与错误快照；若验收要求质量页自动刷新，扩展 `realtime.js` 的 `DATA_KEYS`（当前仅 `taskGraph`、`runRecord`、`eventList`） | `frontend/js/adapter.js`、`frontend/js/realtime.js`（按需） | P6 挂载全部 `REAL_ROUTES` 并提供事件/运行记录持久化；P1/P3/P4 确认数据出口 | `setMode('real')` 后八页均可拉到数据且无 404；状态变化 5 秒内刷新；不需要改页面与渲染代码；`node --check frontend/js/adapter.js` 通过 |
| P2 | P5-C / P5-19 | Mermaid real 源码联调与一致性核对：确认 `/api/mermaid-source` 返回 P1 `to_mermaid()` 的纯源码（不含 Markdown 围栏），前端仍只消费源码字符串 | `frontend/index.html`、`frontend/js/adapter.js`（仅核对，前端当前无需再拼边） | P1 保持 `to_mermaid()` 签名；P6 挂载 `/api/mermaid-source` | real 模式渲染成功；节点、依赖边、状态与 `artifacts/reports/flowchart.md` 一致；`index.html` 不含自行遍历 `tasks` 生成 Mermaid 边的逻辑 |
| P2 | P5-D / P5-20 | 浏览器逐项回归并留记录：状态筛选、DAG 点击高亮与跳转、实时刷新、Mermaid 渲染四项各留一条；建议同时记录 ConfirmedSpec JSON 导出。每条含日期、浏览器/版本、mock 或 real 模式、步骤、预期、实际、截图路径、问题关闭状态 | `docs/p5-interaction-guide.md`（后续获准编辑时） | P5-B/P5-C 完成后提供可访问路由；演示环境需 Mermaid CDN 或本地渲染器 | 四项均有可复核记录；`frontend/tests/p5-interaction.test.js` 只算静态测试，不能替代浏览器回归 |
| — | P5-E | 状态口径统一：本文件已改为“P5-13~P5-16 已有 mock 页面实现、真实接口待接”，消除与 `wbs/p5.md` 的矛盾 | `wbs/p5-task-table.md`（本节，已完成） | 无 | 本文件不再出现“P5-13~P5-16 未实现”；与 `wbs/p5.md:194-197` 的“已实现（mock）”一致 |
| P1 | P5-33 | 设计评审与编排页联调：接通 Design Spec 签收、WBS 与依赖图展示；节点编辑、变更影响、校验、试运行与版本锁定；按「可定制性」场景验证错误依赖阻止启动与旧运行回查 | `frontend/`（设计评审与编排页相关实现，P5 可改范围） | P1 提供签收/版本锁定/影响分析/校验/试运行接口；P2 提供 WBS 与依赖图；P3 提供校验与门禁结论 | 页面展示与 P1/P2/P3 输出一致；新增评审节点可看下游影响；错误依赖校验阻止启动；旧运行仍可回查（来源：`SE-Workflow-Assignment-3.docx` 三 P5 第 3 条、四 答辩验收场景「可定制性」） |
| P1 | P5-34 | 实时执行台与版本审计页联调：接入事件流；接通暂停/重试/审批/回退控制与证据检索；按「人工控制」场景验证暂停不派发、继续恢复、检查点恢复与搜索证据跳回原运行 | `frontend/`（实时执行台与版本审计页相关实现，P5 可改范围） | P1 暂停/继续/重试/审批/检查点恢复接口与事件流；P3 证据引用；P4 执行状态/产物/日志 | 事件流实时更新；暂停后新节点未派发，继续后恢复调度；人工审批、检查点恢复、搜索证据跳回原运行可查（来源：`SE-Workflow-Assignment-3.docx` 三 P5 第 4 条、四 答辩验收场景「人工控制」） |
| P2 | P5-35 | 共同标识展示联调：全页贯穿运行 ID、模板版本、规格版本、节点 ID、尝试编号、时间、事件类型、状态、证据引用；人工操作展示操作者及结果 | `frontend/`（标识展示相关实现，P5 可改范围） | P1 共享标识与操作事件字段；P3 证据引用；P4 尝试编号 | 各视图可按共享标识定位同一运行；人工操作可查操作者与结果（来源：`SE-Workflow-Assignment-3.docx` 四 共同标识） |

### 6.3 已核对完成、不重复排期

| 编号 | 状态 | 代码证据 |
| --- | --- | --- |
| P5-13 页面骨架 | 已完成（mock） | `renderQualityPanel()`、`renderQuality()`、`getQualityResult()` 已存在；仅真实数据未接 |
| P5-14 | 已完成 | `render.js:192 confirmedSpecFromGraph()`、`:289-293` 导出 `confirmed-spec.json` |
| P5-15 | 已完成 | `render.js:623-642 renderErrorPanel()`、`schema.js:130-159` 白名单文案与原因码 |
| P5-16 | 已完成 | `render.js:337-339、499-501、610-612` 已读 `blocked_reasons` 并展示等待/阻塞提示 |
| P5-18 自动化测试 | 已完成 | `orchestrator/tests/test_report.py` 已存在，覆盖流程图包装/落盘与报告结构/导出/异常 |
| P5-19 前端改造 | 已完成 | `index.html:150-182` 消费适配层源码；`orchestrator/tests/test_mermaid_export.py` 覆盖 P1 导出能力 |
| P5-01~P5-12 | 已完成 | 本文件第 2 节任务表所列页面、mock、适配、实时刷新、报告与 demo 调用均已落地 |

### 6.4 提交前验收命令

```bash
node --check frontend/js/adapter.js
node --check frontend/js/render.js
node --check frontend/js/realtime.js
python -m pytest -q
python -m orchestrator.demo
```

> 外部依赖提醒：P5-A1、P5-B、P5-C 的 real 数据与路由由 P6 提供，P3 门禁/评审字段由 P3 提供，P4 demo evidence 由 P4 提供；P5 不修改其目录。在依赖未就绪前，只能完成 mock 口径与前端骨架，不得把 mock 数字当作验收结论。

## 7. 跨模块约定缺失项补登（2026-11-29 全项目一致性校验）

> 扫描口径：递归读取全项目文本类文件，仅提取其他组员负责模块与共享文档中的 P5 约定；P5 自身文件（`frontend/`、`orchestrator/report/`、`docs/p5-interaction-guide.md`、`docs/p5-mermaid-integration.md`、`wbs/p5.md`、本文件）不作为来源。以下条目均为第 2/6 节尚未登记的原文约定，编号顺接 P5-21，不新增需求。

| 编号 | 缺失内容 | 来源文件 | 原文验收 / 依据 |
| --- | --- | --- | --- |
| P5-22 | `ReviewOpinion`：`opinion.decision` PASS / REJECT / ABSTAIN、`opinion.severity` INFO / MEDIUM / HIGH / CRITICAL、`confidence` 0.0 到 1.0、`evidence_refs`、`suggested_fix`；`ConsensusResult`：`consensus.decision` APPROVE / REQUEST_CHANGES / ESCALATE、`score`、`votes`、`dissent`；评审事件 `REVIEW_STARTED`（`session_id`、`reviewer_ids`、`attempt_no`）、`REVIEW_OPINION`（`session_id`、`reviewer_id`、`opinion`）、`REVIEW_CONSENSUS`（`session_id`、`consensus`）；步骤 4「demo 与报告展示三份意见 + 结论 \| P4（demo 调用）+ P5（页面）\| `report.md` 新增"评审意见"小节；质量页显示真实数据」 | `orchestrator/contracts/data-contracts.md:60-110`；`orchestrator/contracts/interface-contracts.md:69-150`；`docs/action-items.md:125-143` | 报告里能看到"谁、什么结论、什么理由"；质量页显示真实数据 |
| P5-23 | `quality.history.list(run_id)`：可直接 JSON 序列化，按评审顺序返回，用于节点详情、失败复盘、评分卡和证据索引；P1 现有 REVIEW_STARTED / REVIEW_OPINION / REVIEW_CONSENSUS 事件：`session_id`、`stage`、`attempt_no`、`reviewer_id`、`assessment/consensus`；P5/P6 尚需将上述读取和可信测试结果接入实际 HTTP 服务、页面和部署 | `P3_Quality_Gate_Assignment3_Latest/docs/p3-assignment3-latest.md:71-75` | 用于节点详情、失败复盘、评分卡和证据索引 |
| P5-24 | P5 接入 `CHECKPOINT_RESTORED`、`HUMAN_APPROVAL_RECORDED` 等控制事件展示 | `engineering-log/weekly/2026-11-27.md:23` | 控制事件可回放操作人与操作结果 |
| P5-25 | P4 → P5 执行台接口：P5 用 `verification.report`、`logs`、`attempts.json` 展示状态、日志、每次尝试与验证结论；P5 执行台展示 `attempts.json` 与 `verification.md`；验证报告含 `status`（`PASSED`/`FAILED`/`SKIPPED`）、`checks[]`、`tests{total,passed,failed,skipped,declared_ids{},cases[]}` | `orchestrator/contracts/p4-execution.md:39,83-96`；`docs/p4-assignment3.md:186`；`engineering-log/weekly/2026-11-29.md:53` | 执行台展示状态、日志、每次尝试与验证结论 |
| P5-26 | 错误码「前端展示位置」：`WORKFLOW_SCHEMA_INVALID`/`WORKFLOW_REF_ERROR` 错误面板 + 字段路径高亮；`CYCLIC_DEPENDENCY` 错误面板 + 依赖图高亮；`MISSING_DEPENDENCY` 任务卡置灰；`AGENT_TIMEOUT` 任务卡重试态；`AGENT_OUTPUT_FORMAT_INVALID` 产物预览；`HIGH_RISK_SECURITY_ISSUE` 阻断标识；`INTERNAL_ERROR` 仅显示通用提示。前端可见字段白名单 `code`、`message`、`details.cycle_task_ids`、`details.task_id`、`details.missing_dependency_id`、`details.has_partial_spec`、`details.has_partial_tasks`、`details.first_failure_log`（仅标识）、`warnings[]`、`attempt_no`、`retry_limit`；黑名单 Python 堆栈、异常类名、服务器绝对路径、内网地址、密钥片段、`spec_raw`、日志全文、其他请求的 `trace_id`/`snapshot_id`。渲染原则：`code` 驱动文案与图标，`details` 驱动定位跳转，`warnings` 走独立告警列表且不影响成功态展示。长期口径读 Workflow JSON 规则清单，不是快照 | `docs/error_memory_contract.md:107-119,241-251`；`orchestrator/agent-policy.md:120-125` | 前端只读白名单字段；异常表增删改须同步通知 P5 |
| P5-27 | P6 real 接口附加约定：`/api/events` 支持 `stream=1` 或 Accept `text/event-stream`，输出 `event: <EventType>`、`data: {"event":...,"data":...}`，最多 120 次、`since` 增量；`P6_API_TOKEN` 存在时支持 `Authorization: Bearer <token>` 或 `?token=`；`/api/quality-result` 返回 `{ok,run_id,status,decisions}`；`/api/quality-trace-matrix` 返回 `{ok,run_id,matrix:[node_id,attempt_no,reference,decision]}`；`/api/error-snapshot` 返回筛选后的异常事件；另有 `/api/artifacts`、`/api/evidence/search?q=` | `p6/api.py:74-82,127-150,285-379`；`README.md:96-107`；`docs/p6-demo-script.md:117-129` | 质量结论、产物引用和证据搜索都挂到同一运行编号 |
| P5-28 | P5 可直接读取 `RunVersionSnapshot`、`ExecutionStepResult` 和事件中的状态、证据与操作结果 | `engineering-log/reviews/p1-assignment3-acceptance.md:47` | 锁定的运行图、产物引用、事件和尝试记录均带共享标识，可回到同一运行 |
| P5-29 | Mermaid 导出细节：`TaskGraph.to_mermaid()` 返回纯 Mermaid 源码，不包含 Markdown 围栏；导出前校验任务图，非法图抛 `TaskGraphInvalidError`；节点 ID 按任务顺序固定为 `N0`、`N1`、`N2`，标签包含任务编号、标题和状态；P1 拥有图和依赖语义，P5 只负责 Markdown 包装、前端渲染与文件输出 | `orchestrator/contracts/interface-contracts.md:11-19`；`engineering-log/decision-log.md:13` | 输出稳定、可转义、非法图被拦截 |
| P5-30 | `orchestrator/demo.py` 为 P4 + P5 共用文件：P5 只加调用，P4 只改执行与 handler 注入，改前互相说一声 | `docs/action-items.md:159` | 共用文件改动不互相覆盖 |

> 本节仅补登其他组员文档中的既有约定；P1~P4、P6 自身任务与其他模块无关内容不在登记范围。
