# P3 质量门禁与评审交付

P3 在两个位置做质量判断。第一道门禁检查 P2 的任务图，放行后才交 P1 调度。第二道门禁检查 P4 已提交的产物和验收证据，结果通过 P1 状态机生效。入口代码和测试均使用 Python 标准库。

## 判定规则与评审清单

| 阶段 | 检查项 | 分值 | 阻断条件 |
| --- | --- | ---: | --- |
| 调度前 | 图结构 | 40 | 空图、任务字段缺失、重复编号、未知依赖、自依赖或依赖环 |
| 调度前 | 交付物 | 25 | 任一任务的交付物为空 |
| 调度前 | 验收条件 | 20 | 任一任务没有有效的验收条件 |
| 调度前 | 需求追踪 | 15 | 缺少已确认需求基线、引用图外任务或未确认需求、任一需求没有任务和测试链接 |
| 执行后 | 产物引用 | 20 | P4 没有提交产物路径 |
| 执行后 | 验收结果 | 50 | 任一计划验收条件没有明确通过的证据 |
| 执行后 | 测试结果 | 30 | 任一计划测试用例失败或缺结果 |

每道门禁满分 100，放行要求至少 85 分且无阻断项。结构、产物引用按是否合格计分，其余维度按通过比例向下取整。支撑类任务可以没有直接的业务需求或测试编号，业务需求整体仍要有测试链接。执行后只有计划关联了测试编号的节点才需要提交测试结果。P6 负责把已审定的规格及测试编号传入，P4 提供产物引用与证据。传入的布尔结果表示调用方已经执行或核验对应检查。

## 退回和回流

| 场景 | 决定 | 调用方处理 |
| --- | --- | --- |
| 任务图通过 | `PASS` | 使用 `approved_graph` 进入 P1 调度流程 |
| 任务图未通过且有剩余轮次 | `RETURN_TO_P2` | 调用 `regenerate(draft, assessment)` 重新生成图。保留已确认需求基线，按新图更新任务与测试的链接 |
| 产物通过 | `PASS` | P1 执行 `APPROVE`，节点从 `REVIEW` 进入 `COMPLETED` |
| 产物未通过且有剩余轮次 | `RETURN_TO_P4` | P1 执行 `REQUEST_CHANGES`，节点从 `REVIEW` 回到 `READY` |
| 退回额度用尽 | `MANUAL_REVIEW` | 图门禁返回空的 `approved_graph`。产物评审保留 `REVIEW`。调用方停止自动流转并展示评审原因 |

默认每个阶段允许退回 2 次，即首评加最多 2 次复评。`issues` 中每条原因包含 `code`、`message`、`task_id`、`details`，`rounds` 保留历次图评审结论。产物评审由调用方按同一运行和任务累计 `previous_returns`，每次 `RETURN_TO_P4` 后累计 1 次。P4 的执行失败重试次数单独计数。产物复评需要重新执行并提交到 `REVIEW`。

## P2、P4 与 P6 接入

- `orchestrator/quality/gate.py` 的 `review_plan` 接收 `Plan`。`Plan.graph` 使用 P1 的 `TaskGraph`，任务验收条件、需求链接、测试链接用 `task_id` 关联。P2 返回失败或取消时，调用方处理生成异常。P2 返回有效结构但内容不合格时，P3 回传结构化原因。
- `codex/deepseek-agent` 中旧版 `WorkflowService.generate()` 的任务以 `id`、`feature_refs`、`acceptance_criteria` 表示。`plan_from_workflow` 可以桥接这一格式，并保留原任务 ID 和依赖。调用方从已确认需求表提供 `feature_to_requirement`，从测试计划提供 `tests_by_task`。
- `orchestrator/quality/review.py` 的 `review_artifact` 返回新任务、评审结论和 P1 事件类型。P6 可用 `dataclasses.asdict` 序列化结论，将真实迁移写入 P1 `TASK_TRANSITION` 日志并附上分数、原因和轮次。图评审发生在运行前，评审历史随候选图保存。

## 需求、任务与测试追踪矩阵

分工表要求覆盖 F-01 至 F-10。当前可读分支中没有找到正式的十条需求原文。下表是按仓库主流程整理的**暂定映射**，正式验收时需用组内需求基线核对编号和需求名称。关联任务采用仓库既有 P1 编号或 P3 模块入口。涉及 P2、P4、P5、P6 的用例列出联调验收点。

| 暂定需求编号 | 候选需求 | 关联任务或实现 | 测试或验收证据 |
| --- | --- | --- | --- |
| F-01 | 录入项目需求 | P6 `requirement` | 联调：输入需求后可按项目重新读取原文 |
| F-02 | 生成并确认设计规格 | P2 规格生成与确认 | 联调：只有确认后的规格进入正式分解 |
| F-03 | 生成可调度任务图 | P2 分解、P1-03 | `test_workflow_payload_maps_original_ids` |
| F-04 | 校验图结构 | P1-03、P3 图评审 | `test_graph_validation_errors_are_preserved` |
| F-05 | 检查验收条件与追踪覆盖 | P3 `assess_plan` | `test_missing_fields_and_test_links_are_rejected`、`test_unconfirmed_requirements_and_stray_metadata_are_rejected` |
| F-06 | 退回重新分解并限制轮次 | P3 `review_plan` | `test_feedback_can_regenerate_and_pass`、`test_return_budget_cannot_be_bypassed_by_changing_requirements` |
| F-07 | 按依赖调度通过门禁的任务 | P1-04、P1-05、P4 运行时 | `test_plan_pass_has_trace_and_can_feed_p1`；P4 的执行与重试另行联调 |
| F-08 | 评审执行产物并评分 | P3 `review_artifact` | `test_artifact_review_approves_only_with_evidence`、`test_artifact_review_enforces_p1_state_and_missing_output` |
| F-09 | 限制产物返工并可转人工 | P1-04、P3 `review_artifact` | `test_artifact_return_and_hold` |
| F-10 | 展示与导出质量结果 | P5 展示、P6 集成 | 联调：页面或报告能按需求编号查到关联任务、测试与评审结论 |

## 自测

在仓库根目录运行 `python -m pytest orchestrator/tests/test_quality_gate.py -v`，或全量 `python -m pytest -q`（推荐，已修复质量门禁模块路径后全量可跑，实测 101 passed）。测试覆盖通过、重复任务、未知依赖、循环、空图、缺失字段、追踪缺口、重新分解、轮次耗尽、产物返工与人工复核。

本次自测 10 项通过。另用 `codex/deepseek-agent` 分支的 `examples/campus-service.md` 运行规则分解器，输出 20 个任务和 3 项功能。第一次故意省略评审元数据以验证拦截，回调调用实际分解器重新生成并补齐需求和测试链接，第二轮通过，P1 可取得 20 个任务的拓扑顺序。测试使用样例编号，P4 的真实产物仍待联调。
