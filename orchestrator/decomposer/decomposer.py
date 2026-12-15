"""P2 分解器：把已确认规格分解为带依赖的任务图，并执行三项校验。

三项校验（设计文档 2.2 节，编号重复 / 前置存在 / 依赖无环）复用 P1 契约的
``validate_task_graph``：校验不通过时整份计划退回，抛出带可读原因列表的
``GraphRejectedError``，本轮无任务产出。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from orchestrator.core.task_graph import (
    TaskGraph,
    TaskNode,
    TaskStatus,
    ValidationResult,
    require_valid_graph,
    validate_task_graph,
)
from orchestrator.decomposer.errors import (
    GraphRejectedError,
    PlanInvalidError,
)
from orchestrator.decomposer.model_gateway import (
    DecompositionPlan,
    ModelGateway,
)
from orchestrator.decomposer.spec import ConfirmedSpec

ALLOWED_STATUS = {status.value for status in TaskStatus}


@dataclass(frozen=True)
class TaskPlanningMetadata:
    """P2 产出、供 P3 计划评审消费的任务级证据与追溯信息。"""

    acceptance_criteria: tuple[str, ...] = ()
    requirement_ids: tuple[str, ...] = ()
    acceptance_ids: tuple[str, ...] = ()
    test_ids: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()
    wbs_id: str = ""
    source_stage_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "acceptance_criteria": list(self.acceptance_criteria),
            "requirement_ids": list(self.requirement_ids),
            "acceptance_ids": list(self.acceptance_ids),
            "test_ids": list(self.test_ids),
            "source_refs": list(self.source_refs),
            "wbs_id": self.wbs_id,
            "source_stage_id": self.source_stage_id,
        }

    def to_p3_payload(self) -> dict[str, Any]:
        """转为 P3 ``PlannedTask`` 可直接消费的字段。"""
        return {
            "criteria": list(self.acceptance_criteria),
            "requirement_ids": list(self.requirement_ids),
            "test_ids": list(self.test_ids),
        }


@dataclass(frozen=True)
class DecompositionResult:
    """分解结果快照：任务图、拓扑顺序、追溯元数据与本次路由模式。"""

    spec_id: str
    graph: TaskGraph
    ordered_task_ids: tuple[str, ...]
    mode: str
    validation: ValidationResult
    task_metadata: dict[str, TaskPlanningMetadata] = field(default_factory=dict)


def _string_tuple(raw: Any, key: str, task_id: str) -> tuple[str, ...]:
    value = raw.get(key) or ()
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise PlanInvalidError(
            f"任务 {task_id} 的 {key} 必须是数组",
            {"task_id": task_id, "field": key},
        )
    return tuple(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))


def extract_planning_metadata(plan: DecompositionPlan) -> dict[str, TaskPlanningMetadata]:
    """从分解计划抽取任务级验收、测试与需求来源，不修改契约 TaskGraph。"""
    metadata: dict[str, TaskPlanningMetadata] = {}
    for raw in plan.tasks:
        task_id = str(raw.get("task_id") or "").strip()
        if not task_id:
            continue
        metadata[task_id] = TaskPlanningMetadata(
            acceptance_criteria=_string_tuple(raw, "acceptance_criteria", task_id),
            requirement_ids=_string_tuple(raw, "requirement_ids", task_id),
            acceptance_ids=_string_tuple(raw, "acceptance_ids", task_id),
            test_ids=_string_tuple(raw, "test_ids", task_id),
            source_refs=_string_tuple(raw, "source_refs", task_id),
            wbs_id=str(raw.get("wbs_id") or "").strip(),
            source_stage_id=str(raw.get("source_stage_id") or "").strip(),
        )
    return metadata


def plan_to_graph(plan: DecompositionPlan) -> TaskGraph:
    """把分解计划映射为契约 TaskGraph，结构不合法时抛 PlanInvalidError。"""
    nodes: list[TaskNode] = []
    for index, raw in enumerate(plan.tasks):
        task_id = str(raw.get("task_id") or "").strip()
        title = str(raw.get("title") or "").strip()
        role = str(raw.get("role") or "").strip()
        if not task_id:
            raise PlanInvalidError(
                f"第 {index + 1} 个任务缺少 task_id",
                {"task_index": index},
            )
        if not title:
            raise PlanInvalidError(
                f"任务 {task_id} 缺少标题",
                {"task_id": task_id},
            )
        if not role:
            raise PlanInvalidError(
                f"任务 {task_id} 缺少执行角色",
                {"task_id": task_id},
            )
        status_raw = str(raw.get("status") or TaskStatus.PLANNED.value).strip()
        if status_raw not in ALLOWED_STATUS:
            raise PlanInvalidError(
                f"任务 {task_id} 的状态 {status_raw} 不在契约状态机取值范围内",
                {"task_id": task_id, "status": status_raw},
            )
        dependencies_raw = raw.get("dependencies") or ()
        if not isinstance(dependencies_raw, (list, tuple)):
            raise PlanInvalidError(
                f"任务 {task_id} 的 dependencies 必须是数组",
                {"task_id": task_id},
            )
        dependencies = tuple(str(dep).strip() for dep in dependencies_raw if str(dep).strip())
        try:
            priority = int(raw.get("priority", 100))
        except (TypeError, ValueError) as exc:
            raise PlanInvalidError(
                f"任务 {task_id} 的 priority 必须是整数",
                {"task_id": task_id},
            ) from exc
        nodes.append(
            TaskNode(
                task_id=task_id,
                title=title,
                role=role,
                status=TaskStatus(status_raw),
                dependencies=dependencies,
                priority=priority,
                deliverable=str(raw.get("deliverable") or "").strip(),
                skip_condition=str(raw.get("skip_condition") or "").strip(),
            )
        )
    return TaskGraph(
        graph_id=plan.graph_id,
        version=plan.version,
        tasks=tuple(nodes),
    )


def _reject(graph: TaskGraph, validation: ValidationResult) -> None:
    """校验不通过：整份计划退回，给出结构化且可读的原因列表。"""
    reasons = [
        {
            "code": issue.code,
            "message": issue.message,
            "task_id": issue.task_id,
            "details": dict(issue.details),
        }
        for issue in validation.issues
    ]
    raise GraphRejectedError(
        "任务图未通过三项校验，整份计划退回："
        + "；".join(f"[{r['code']}] {r['message']}" for r in reasons),
        {"graph_id": graph.graph_id, "reasons": reasons},
    )


def decompose(
    spec: ConfirmedSpec,
    gateway: ModelGateway | None = None,
) -> DecompositionResult:
    """分解已确认规格：生成任务图并通过三项校验。

    - ``gateway`` 缺省时按密钥配置自动路由（无密钥自动走模拟）。
    - 校验不通过抛 ``GraphRejectedError``（可读原因），计划不进入调度。
    - 校验通过返回分解结果快照，任务图可直接交给 P1 调度器。
    """
    gateway = gateway or ModelGateway()
    plan = gateway.generate_plan(spec)
    metadata = extract_planning_metadata(plan)
    graph = plan_to_graph(plan)

    validation = validate_task_graph(graph)
    if not validation.valid:
        _reject(graph, validation)

    ordered_task_ids = require_valid_graph(graph)
    return DecompositionResult(
        spec_id=spec.spec_id,
        graph=graph,
        ordered_task_ids=ordered_task_ids,
        mode=gateway.mode,
        validation=validation,
        task_metadata=metadata,
    )


def result_to_dict(result: DecompositionResult) -> dict[str, Any]:
    """把分解结果转为可序列化字典（供接口层与前端使用）。"""
    return {
        "spec_id": result.spec_id,
        "mode": result.mode,
        "graph_id": result.graph.graph_id,
        "graph_version": result.graph.version,
        "ordered_task_ids": list(result.ordered_task_ids),
        "tasks": [
            {
                "task_id": task.task_id,
                "title": task.title,
                "role": task.role,
                "status": task.status.value,
                "dependencies": list(task.dependencies),
                "priority": task.priority,
                "deliverable": task.deliverable,
                "skip_condition": task.skip_condition,
                "planning": result.task_metadata.get(task.task_id, TaskPlanningMetadata()).to_dict(),
            }
            for task in result.graph.tasks
        ],
    }


def to_p3_plan_payload(result: DecompositionResult) -> dict[str, dict[str, list[str]]]:
    """把 P2 追溯元数据转换为 P3 ``PlannedTask`` 构造参数。"""
    return {
        task_id: metadata.to_p3_payload()
        for task_id, metadata in result.task_metadata.items()
    }
