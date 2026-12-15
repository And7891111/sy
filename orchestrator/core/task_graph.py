"""Task graph structures and deterministic validation."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from html import escape
from typing import Any, Iterable

from orchestrator.core.errors import TaskGraphInvalidError


class TaskStatus(str, Enum):
    """Normal lifecycle states plus explicit control outcomes."""

    PLANNED = "PLANNED"
    WAITING = "WAITING"
    READY = "READY"
    RUNNING = "RUNNING"
    REVIEW = "REVIEW"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    PAUSED = "PAUSED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


NORMAL_STATUS_ORDER = (
    TaskStatus.PLANNED,
    TaskStatus.WAITING,
    TaskStatus.READY,
    TaskStatus.RUNNING,
    TaskStatus.REVIEW,
    TaskStatus.COMPLETED,
)


@dataclass(frozen=True)
class TaskNode:
    task_id: str
    title: str
    role: str
    status: TaskStatus = TaskStatus.PLANNED
    dependencies: tuple[str, ...] = ()
    priority: int = 100
    deliverable: str = ""
    skip_condition: str = ""


@dataclass(frozen=True)
class TaskGraph:
    graph_id: str
    version: str
    tasks: tuple[TaskNode, ...] = ()

    @property
    def by_id(self) -> dict[str, TaskNode]:
        return {task.task_id: task for task in self.tasks}

    def to_mermaid(self) -> str:
        """Return deterministic raw Mermaid source for this task graph."""
        validation = validate_task_graph(self)
        if not validation.valid:
            raise TaskGraphInvalidError(
                "非法任务图不能导出 Mermaid",
                {
                    "issues": [
                        {
                            "code": issue.code,
                            "message": issue.message,
                            "task_id": issue.task_id,
                            "details": dict(issue.details),
                        }
                        for issue in validation.issues
                    ]
                },
            )

        def comment_value(value: str) -> str:
            single_line = value.replace("\r\n", " ").replace("\r", " ").replace(
                "\n", " "
            )
            return escape(single_line.strip(), quote=False)

        def label_value(value: str) -> str:
            normalized = value.replace("\r\n", "\n").replace("\r", "\n")
            return escape(normalized.strip(), quote=True).replace("\n", "<br/>")

        node_ids = {
            task.task_id: f"N{index}"
            for index, task in enumerate(self.tasks)
        }
        lines = [
            f"%% graph: {comment_value(self.graph_id)}@{comment_value(self.version)}",
            "flowchart LR",
        ]
        for task in self.tasks:
            label = "<br/>".join(
                (
                    label_value(task.task_id),
                    label_value(task.title),
                    label_value(task.status.value),
                )
            )
            lines.append(f'    {node_ids[task.task_id]}["{label}"]')

        for task in self.tasks:
            for dependency in dict.fromkeys(task.dependencies):
                lines.append(
                    f"    {node_ids[dependency]} --> {node_ids[task.task_id]}"
                )
        return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    task_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    issues: tuple[ValidationIssue, ...] = ()


def _build_edges(
    graph: TaskGraph,
) -> tuple[dict[str, list[str]], dict[str, int]]:
    known_ids = {task.task_id for task in graph.tasks}
    successors: dict[str, list[str]] = {task_id: [] for task_id in known_ids}
    indegree: dict[str, int] = {}
    for task in graph.tasks:
        valid_dependencies = [
            dependency
            for dependency in dict.fromkeys(task.dependencies)
            if dependency in known_ids and dependency != task.task_id
        ]
        indegree[task.task_id] = len(valid_dependencies)
        for dependency in valid_dependencies:
            successors[dependency].append(task.task_id)
    return successors, indegree


def _kahn(
    graph: TaskGraph,
) -> tuple[tuple[str, ...], list[str]]:
    successors, indegree = _build_edges(graph)
    order_index = {task.task_id: index for index, task in enumerate(graph.tasks)}
    queue = deque(
        task.task_id for task in graph.tasks if indegree[task.task_id] == 0
    )
    ordered: list[str] = []
    while queue:
        current = queue.popleft()
        ordered.append(current)
        for child in sorted(
            successors[current],
            key=lambda task_id: order_index[task_id],
        ):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    remaining = [
        task_id for task_id, degree in indegree.items() if degree > 0
    ]
    return tuple(ordered), remaining


def validate_task_graph(graph: TaskGraph) -> ValidationResult:
    issues: list[ValidationIssue] = []
    seen: set[str] = set()
    known: set[str] = set()

    for task in graph.tasks:
        if not task.task_id.strip():
            issues.append(
                ValidationIssue("EMPTY_TASK_ID", "任务编号不能为空")
            )
            continue
        if task.task_id in seen:
            issues.append(
                ValidationIssue(
                    "DUPLICATE_TASK_ID",
                    f"任务编号重复：{task.task_id}",
                    task.task_id,
                )
            )
        seen.add(task.task_id)
        known.add(task.task_id)
        if not task.title.strip():
            issues.append(
                ValidationIssue(
                    "EMPTY_TASK_TITLE",
                    f"任务 {task.task_id} 缺少标题",
                    task.task_id,
                )
            )
        if not task.role.strip():
            issues.append(
                ValidationIssue(
                    "EMPTY_TASK_ROLE",
                    f"任务 {task.task_id} 缺少角色",
                    task.task_id,
                )
            )

    for task in graph.tasks:
        for dependency in dict.fromkeys(task.dependencies):
            if dependency == task.task_id:
                issues.append(
                    ValidationIssue(
                        "SELF_DEPENDENCY",
                        f"任务 {task.task_id} 不能依赖自身",
                        task.task_id,
                        {"dependency_id": dependency},
                    )
                )
            elif dependency not in known:
                issues.append(
                    ValidationIssue(
                        "UNKNOWN_DEPENDENCY",
                        f"任务 {task.task_id} 依赖了未知任务 {dependency}",
                        task.task_id,
                        {
                            "task_id": task.task_id,
                            "missing_dependency_id": dependency,
                        },
                    )
                )

    if not issues:
        _, cycle_tasks = _kahn(graph)
        if cycle_tasks:
            issues.append(
                ValidationIssue(
                    "CYCLIC_DEPENDENCY",
                    "任务依赖存在循环",
                    details={"cycle_task_ids": cycle_tasks},
                )
            )

    return ValidationResult(valid=not issues, issues=tuple(issues))


def topological_order(graph: TaskGraph) -> tuple[str, ...]:
    result = validate_task_graph(graph)
    if not result.valid:
        raise TaskGraphInvalidError(
            "任务图无法拓扑排序",
            {"issues": [issue.code for issue in result.issues]},
        )
    order, _ = _kahn(graph)
    return order


def require_valid_graph(graph: TaskGraph) -> tuple[str, ...]:
    result = validate_task_graph(graph)
    if not result.valid:
        raise TaskGraphInvalidError(
            "任务图校验失败",
            {
                "issues": [
                    {
                        "code": issue.code,
                        "message": issue.message,
                        "task_id": issue.task_id,
                        "details": dict(issue.details),
                    }
                    for issue in result.issues
                ]
            },
        )
    return topological_order(graph)
