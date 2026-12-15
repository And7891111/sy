"""Multi-wave DAG execution loop owned by the P1 orchestrator."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import Enum

from orchestrator.core.errors import LoopContractError
from orchestrator.core.scheduler import schedule
from orchestrator.core.state_machine import TransitionEvent, transition_task
from orchestrator.core.task_graph import (
    TaskGraph,
    TaskNode,
    TaskStatus,
    require_valid_graph,
)


TaskTransform = Callable[[TaskNode], TaskNode]


class LoopTerminal(str, Enum):
    COMPLETED = "COMPLETED"
    WAITING_FOR_REVIEW = "WAITING_FOR_REVIEW"
    WAITING_FOR_HUMAN = "WAITING_FOR_HUMAN"
    BLOCKED = "BLOCKED"
    STALLED = "STALLED"
    MAX_ROUNDS = "MAX_ROUNDS"


@dataclass(frozen=True)
class LoopRound:
    round_no: int
    runnable_task_ids: tuple[str, ...]
    executed_task_ids: tuple[str, ...]
    reviewed_task_ids: tuple[str, ...]
    blocked_reasons: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class LoopResult:
    terminal: LoopTerminal
    graph: TaskGraph
    rounds: tuple[LoopRound, ...]
    reason: str = ""


def _replace_task(graph: TaskGraph, updated: TaskNode) -> TaskGraph:
    return replace(
        graph,
        tasks=tuple(
            updated if task.task_id == updated.task_id else task
            for task in graph.tasks
        ),
    )


def _validate_callback_result(
    original: TaskNode,
    updated: TaskNode,
    callback_name: str,
) -> None:
    expected = replace(original, status=updated.status)
    if updated != expected or not isinstance(updated.status, TaskStatus):
        raise LoopContractError(
            f"{callback_name} 只能返回同一任务的新状态快照",
            {
                "task_id": original.task_id,
                "returned_task_id": updated.task_id,
                "callback": callback_name,
            },
        )


def _promote_ready_tasks(graph: TaskGraph) -> TaskGraph:
    current = graph
    for task in graph.tasks:
        if task.status is TaskStatus.PLANNED:
            current = _replace_task(
                current,
                transition_task(task, TransitionEvent.QUEUE),
            )

    by_id = {task.task_id: task for task in current.tasks}
    for task_id, task in list(by_id.items()):
        if task.status is not TaskStatus.WAITING:
            continue
        if all(
            by_id[dependency].status
            in {TaskStatus.COMPLETED, TaskStatus.SKIPPED}
            for dependency in task.dependencies
        ):
            updated = transition_task(task, TransitionEvent.MARK_READY)
            current = _replace_task(current, updated)
            by_id[task_id] = updated
    return current


def _terminal_for(graph: TaskGraph, rounds: tuple[LoopRound, ...]) -> LoopResult:
    statuses = {task.status for task in graph.tasks}
    if statuses <= {TaskStatus.COMPLETED, TaskStatus.SKIPPED}:
        return LoopResult(LoopTerminal.COMPLETED, graph, rounds)
    if TaskStatus.FAILED in statuses or TaskStatus.PAUSED in statuses:
        return LoopResult(
            LoopTerminal.WAITING_FOR_HUMAN,
            graph,
            rounds,
            "存在 FAILED 或 PAUSED 任务",
        )
    if TaskStatus.REVIEW in statuses:
        return LoopResult(
            LoopTerminal.WAITING_FOR_REVIEW,
            graph,
            rounds,
            "存在尚未批准或退回的 REVIEW 任务",
        )
    return LoopResult(
        LoopTerminal.BLOCKED,
        graph,
        rounds,
        "没有可运行任务，且未达到完成状态",
    )


def run_task_graph(
    graph: TaskGraph,
    execute: TaskTransform,
    review: TaskTransform | None = None,
    *,
    max_rounds: int = 100,
) -> LoopResult:
    """Execute all currently reachable tasks and re-schedule after each wave.

    ``execute`` adapts P4 and must return the same task with only its status
    changed. ``review`` adapts P3: it may run multiple reviewer agents,
    exchange opinions, and form a consensus, but must return the task after at
    most one lifecycle transition (APPROVE, REQUEST_CHANGES, or unchanged
    REVIEW when escalation is required).
    """
    if max_rounds < 1:
        raise ValueError("max_rounds 必须大于或等于 1")

    require_valid_graph(graph)
    current = _promote_ready_tasks(graph)
    rounds: list[LoopRound] = []

    for round_no in range(1, max_rounds + 1):
        schedule_result = schedule(current)
        if not schedule_result.runnable_task_ids:
            return _terminal_for(current, tuple(rounds))

        executed: list[str] = []
        reviewed: list[str] = []
        progressed = False

        for task_id in schedule_result.runnable_task_ids:
            task = current.by_id[task_id]
            updated = execute(task)
            _validate_callback_result(task, updated, "execute")
            progressed = progressed or updated.status is not task.status
            current = _replace_task(current, updated)
            executed.append(task_id)

            if updated.status is TaskStatus.REVIEW and review is not None:
                final = review(updated)
                _validate_callback_result(updated, final, "review")
                progressed = progressed or final.status is not updated.status
                current = _replace_task(current, final)
                reviewed.append(task_id)

        rounds.append(
            LoopRound(
                round_no=round_no,
                runnable_task_ids=schedule_result.runnable_task_ids,
                executed_task_ids=tuple(executed),
                reviewed_task_ids=tuple(reviewed),
                blocked_reasons=dict(schedule_result.blocked_reasons),
            )
        )
        if not progressed:
            return LoopResult(
                LoopTerminal.STALLED,
                current,
                tuple(rounds),
                "执行和审核回调均未改变任务状态",
            )
        current = _promote_ready_tasks(current)

    return LoopResult(
        LoopTerminal.MAX_ROUNDS,
        current,
        tuple(rounds),
        f"达到最大编排轮数 {max_rounds}",
    )
