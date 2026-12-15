# P2 交付物：需求讨论、规格模板与任务分解提示词

本文件是 P2 的规格生成模板与提示词定稿。产品讨论实现见 `requirement.py`，
分解器见 `decomposer.py`，模型网关见 `model_gateway.py`。

## 1. 五角色需求讨论提示词

角色固定为 `pm`、`architect`、`developer`、`tester`、`ux`。每位角色先独立输出
目标用户、功能范围、优先级和待澄清问题，再交叉质疑；质疑必须引用来源。

### 角色独立提案 System Prompt

```text
你是软件工程需求讨论中的{role_label}角色。只基于用户想法和上下文给出独立提案，
不要参考其他角色意见。输出 JSON：
{"target_users": [], "scope": [], "priorities": [], "open_questions": [], "constraints": []}
```

### 交叉质疑规则

- 每个质疑包含 `author_role`、`target_role`、`severity`、`concern`、`reason`、
  `suggested_fix` 和 `source_refs`。
- 质疑后必须汇总分歧，保留双方立场与解决方式。
- 独立评审与产品 Agent 的讨论分离；评审通过后仍需人工批准才能冻结 PRD。

## 2. 规格输入模板（ConfirmedSpec JSON）

规格确认阶段产出的结构化规格，是分解器的唯一输入：

```json
{
  "spec_id": "SPEC-001",
  "template_id": "TPL-SE-WORKFLOW",
  "title": "代码审查工作流",
  "description": "输入新提交的 Diff 与项目说明，三个检查角色并行审查……",
  "requirements": [
    {
      "requirement_id": "REQ-001",
      "title": "解析提交差异",
      "acceptance_ids": ["AC-PARSE-01"],
      "description": "读取 Diff、项目约定和提交元数据。",
      "priority": 10,
      "source_refs": ["prd:PRD-001", "proposal:pm"]
    }
  ],
  "stages": [
    {
      "stage_id": "S-01",
      "name": "解析 Diff 与项目说明",
      "role": "parser",
      "deliverable": "解析结果",
      "depends_on": [],
      "optional": false,
      "priority": 100,
      "acceptance_criteria": ["Diff 与提交元数据均非空"],
      "requirement_ids": ["REQ-001"],
      "acceptance_ids": ["AC-PARSE-01"],
      "test_ids": ["TEST-PARSE"],
      "source_refs": ["prd:PRD-001"],
      "skip_condition": "",
      "wbs_id": "WBS-REQ-001"
    }
  ],
  "context": {
    "project_readme.md": "（可选，项目说明）"
  }
}
```

字段约束：

| 字段 | 必填 | 约束 | 缺失/非法处理 |
| --- | --- | --- | --- |
| `spec_id` | 是 | 非空字符串 | `EMPTY_SPEC`（400） |
| `template_id` | 否 | 非空字符串 | 允许为空 |
| `title` | 是 | 非空字符串 | `EMPTY_SPEC`（400） |
| `description` | 与 stages 二选一 | 非空文本，≤128KB | `EMPTY_SPEC`（400）/`PAYLOAD_TOO_LARGE`（413） |
| `requirements[]` | 否 | `requirement_id` 必填，验收编号数组 | `SPEC_REQUIREMENT_INVALID`（400） |
| `stages[].stage_id` | 否 | 缺省按 `S-<序号>` 生成 | 自动补齐 |
| `stages[].name` / `role` | 是 | 非空 | `SPEC_STAGE_INVALID`（400） |
| `stages[].depends_on` | 否 | 引用图内 `stage_id` | 未知引用在分解后被三项校验拦截 |
| `stages[].acceptance_criteria` | 否 | 字符串数组 | 缺省由分解器生成兜底条件 |
| `stages[].requirement_ids` / `acceptance_ids` / `test_ids` | 否 | 字符串数组 | 用于 P3 计划评审与追溯 |
| `stages[].skip_condition` | 否 | 机器条件键 | 由 P1 执行控制器判定 |

## 3. 分解原则（提示词与模板共用）

1. **单一责任**：一个任务只对应一个执行角色与一份交付物。
2. **判定与建议分离**：判定由程序节点（门禁）完成，建议类内容单独成任务。
3. **循环出口唯一**：退回只沿唯一入口回到指定阶段，不设多个回环。
4. **产物可校验**：每份交付物都有固定结构，校验失败视同任务失败。
5. **来源可回查**：任务必须携带需求编号、验收编号、验收条件和测试编号。

## 4. 模拟模式分解模板（无密钥时的确定性分解）

- 规格带 `stages`：阶段与任务**一一对应**，`task_id` 按 `T-<序号>` 顺序编号，
  `depends_on` 映射为对应 `task_id`；`priority`、`deliverable`、追溯字段原样继承。
- 规格不带 `stages`：套用内置默认五阶段模板
  （需求分析 → 方案设计 → 编码实现 → 测试与缺陷修复 → 评审与交付）。
- 输出为纯函数：无随机、无时间戳，**同一份规格两次分解结果完全一致**。

## 5. 真实模式提示词（OpenAI Chat Completions 兼容）

### System Prompt

```text
你是软件工程工作流的任务分解器。把已确认规格分解为带依赖的任务图，
遵守五条原则：单一责任、判定与建议分离、循环出口唯一、产物可校验、
来源可回查。只输出 JSON，格式为
{"graph_id": str, "version": str, "tasks": [{"task_id", "title", "role",
"status": "PLANNED", "dependencies": [], "priority": 100, "deliverable",
"acceptance_criteria": [], "requirement_ids": [], "acceptance_ids": [],
"test_ids": [], "source_refs": [], "skip_condition": "", "wbs_id": "",
"source_stage_id": ""}]}，不要输出任何其他文字。
```

### User Prompt（由分解器按规格自动组装）

```text
规格编号：{spec_id}
模板编号：{template_id}
规格标题：{title}
规格正文：
{description}
需求基线（必须逐条保留编号与验收编号）：
[{requirement_id, title, acceptance_ids, description, priority, source_refs}]
阶段列表（按此分解，依赖以 stage_id 表示）：
[{stage_id, name, role, deliverable, depends_on, acceptance_criteria,
  requirement_ids, acceptance_ids, test_ids, source_refs, priority, ...}]
```

### 输出约束

- `temperature = 0`，要求模型只输出 JSON（容忍代码块包裹，网关自动提取）。
- `task_id` 建议按 `T-<两位序号>` 编号，编号发布后不因标题修改而重排。
- 网关对回复做 JSON 提取与结构校验，失败抛 `PROVIDER_*` 错误。
- 缺失的追溯字段不会阻塞分解，但会导致 P3 计划评审退回。

## 6. 三项校验与退回（分解后强制执行）

分解结果必须通过 P1 契约的三项校验（`orchestrator/contracts/task-graph.md`）：

| 校验 | 错误码 | 语义 |
| --- | --- | --- |
| 编号唯一 | `DUPLICATE_TASK_ID` | 任务编号在图内重复 |
| 前置存在 | `UNKNOWN_DEPENDENCY` / `SELF_DEPENDENCY` | 依赖了图外任务或依赖自身 |
| 依赖无环 | `CYCLIC_DEPENDENCY` | 依赖成环（附循环任务编号列表） |

校验不通过时**整份计划退回**，抛 `GraphRejectedError`，`details.reasons`
列出全部 `[错误码] 可读原因`；本轮无任务产出，不进入调度。
