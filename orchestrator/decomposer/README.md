# P2 产品 Agent、需求工程与任务规划

P2 负责作业3中的需求讨论、规格确认、PM 规划与任务图生成。实现集中在
`orchestrator/decomposer/`，不修改 P1 编排内核、P3 质量门禁或 P4/P5 的目录。

## 作业3分工对照

| 分工要求 | 实现 | 证据 |
| --- | --- | --- |
| 产品 Agent 输出目标用户、功能范围、优先级和待澄清问题 | `requirement.py`（`ProductAgent.start_session` / `RoleProposal`） | `tests/test_product_workflow.py::test_five_role_independent_proposals` |
| 五角色独立提案、交叉质疑、分歧汇总、独立评审与人工批准 | `requirement.py`（`cross_examine` / `submit_review` / `revise` / `approve_prd`） | `test_cross_examination_and_revision_keep_sources`、`test_prd_requires_review_and_human_approval` |
| 确认后冻结 PRD，保留意见来源及修订 | `requirement.py`（`PrdPackage`、`RequirementSession`） | PRD 的 `source_refs` / `change_notes` / `approval` |
| PM 签收 Design Spec，保留原需求与验收编号 | `planning.py`（`PmPlanner.sign_handoff`） | `test_unacknowledged_design_handoff_blocks_planning` |
| 分层 WBS 与可执行依赖图 | `planning.py`（`build_wbs`）、`decomposer.py`（`decompose`） | `PlanningResult.wbs` / `decomposition.graph` |
| 支持导入已有规格 | `service.py`（`ProductWorkflowService.import_spec`） | `test_import_existing_spec_from_path` |
| 同一模板换两份规格生成不同 WBS 与验收映射 | `samples/spec-chat-001.json`、`samples/spec-content-community-001.json` | `test_two_specs_same_template_produce_different_wbs` |
| 每个任务的需求来源可回查 | `spec.py`、`model_gateway.py`、`decomposer.py`（`TaskPlanningMetadata`） | `test_each_task_has_traceable_requirement_source` |

## 交付物清单

| 文件 | 说明 |
| --- | --- |
| `requirement.py` | 五角色提案、质疑、分歧、独立评审、人工批准、PRD 冻结与修订留痕 |
| `planning.py` | Design Spec 签收、分层 WBS、追溯矩阵、PRD→ConfirmedSpec |
| `service.py` | P2 对外统一 Python API，供演示和 P6 HTTP 路由调用 |
| `spec.py` | `ConfirmedSpec` / `SpecStage` / `RequirementSource` 输入契约 |
| `decomposer.py` | 规格分解、三项校验、任务级追溯元数据、P3 载荷转换 |
| `model_gateway.py` | 无密钥自动 mock；有密钥走 OpenAI 兼容协议；透传追溯字段 |
| `prompts.md` | 规格模板、讨论提示词与分解提示词 |
| `samples/` | 聊天、内容社区、代码审查、课程任务、成环反例五份可复现规格 |
| `tests/` | P2 全部单元测试 |

## 快速使用

```python
from orchestrator.decomposer import ProductWorkflowService, ModelGateway

service = ProductWorkflowService(gateway=ModelGateway(api_key=None))
result = service.run_from_idea(
    "为项目团队搭建在线需求讨论与任务编排工作台",
    prd_id="PRD-DEMO",
    operator="user-1",
    context={"target_users": "项目团队"},
)

print(result.session.status)                    # APPROVED
print(result.planning.decomposition.graph)      # 契约 TaskGraph
print(result.planning.traceability)             # 需求 → 任务 → 测试 → 验收
print(result.to_dict())                         # 可序列化快照
```

导入已有规格并生成任务图：

```python
spec = service.import_spec("orchestrator/decomposer/samples/spec-chat-001.json")
plan = service.plan(prd, spec)
```

把 P2 追溯信息交给 P3：

```python
from orchestrator.decomposer import to_p3_plan_payload
from orchestrator.quality.gate import PlannedTask, Plan, assess_plan

metadata = to_p3_plan_payload(plan.decomposition)
planned = {task_id: PlannedTask(**fields) for task_id, fields in metadata.items()}
assessment = assess_plan(Plan(plan.decomposition.graph, required_ids, planned))
```

## 运行方式

```bash
# P2 演示：完整需求流程 + 分解 + 成环拦截
python -m orchestrator.decomposer.demo

# 仅 P2 测试
python -m pytest -q orchestrator/decomposer/tests

# 全量回归
python -m pytest -q
```

真实模型模式：设置 `LLM_API_KEY`（可选 `LLM_BASE_URL`、`LLM_MODEL`）后，
任务分解自动走真实模型；未配置时永远走确定性 mock。产品讨论默认使用离线
规则版，也可通过 `proposal_generator` 注入真实模型生成器，产出仍受同一评审与
人工批准门禁约束。

## 模块边界与协作

- 上游：P5 规格确认页或 P1 架构 Agent 的已确认 Design Spec。
- 下游：P1 消费契约 `TaskGraph`；P3 消费 `TaskPlanningMetadata` 转换出的
  `criteria` / `requirement_ids` / `test_ids`；P5 展示 WBS、依赖图与追溯矩阵。
- P2 只生成和校验任务图，不推进任务状态。
- `orchestrator/core/`、`orchestrator/contracts/`、`orchestrator/quality/`、
  `orchestrator/sandbox/`、`frontend/`、`src/` 均只读。
