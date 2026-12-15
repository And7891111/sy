"""Deterministic task scheduling for a validated task graph."""

from __future__ import annotations

from dataclasses import dataclass

from orchestrator.core.task_graph import (
    TaskGraph,
    TaskStatus,
    require_valid_graph,
)

DEPENDENCY_SATISFIED_STATUSES = frozenset(
    {TaskStatus.COMPLETED, TaskStatus.SKIPPED}
)


@dataclass(frozen=True)
class ScheduleResult:
    ordered_task_ids: tuple[str, ...]
    runnable_task_ids: tuple[str, ...]
    blocked_reasons: dict[str, tuple[str, ...]]


def schedule(task_graph: TaskGraph) -> ScheduleResult:
    ordered = require_valid_graph(task_graph)
    if not ordered:
        return ScheduleResult((), (), {})

    graph_by_id = task_graph.by_id
    order_index = {task_id: index for index, task_id in enumerate(ordered)}
    blocked_reasons: dict[str, tuple[str, ...]] = {}
    runnable: list[str] = []

    for task_id in ordered:
        task = graph_by_id[task_id]
        if task.status is not TaskStatus.READY:
            blocked_reasons[task_id] = ("STATUS_NOT_READY",)
            continue
        unfinished = tuple(
            f"DEPENDENCY_NOT_COMPLETED:{dependency}"
            for dependency in task.dependencies
            if graph_by_id[dependency].status not in DEPENDENCY_SATISFIED_STATUSES
        )
        if unfinished:
            blocked_reasons[task_id] = unfinished
        else:
            runnable.append(task_id)

    runnable.sort(
        key=lambda task_id: (
            graph_by_id[task_id].priority,
            order_index[task_id],
        )
    )
    return ScheduleResult(
        ordered_task_ids=ordered,
        runnable_task_ids=tuple(runnable),
        blocked_reasons=blocked_reasons,
    )
