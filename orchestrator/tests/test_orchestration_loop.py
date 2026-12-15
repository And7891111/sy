from dataclasses import replace

import pytest

from orchestrator.core.errors import LoopContractError, TaskGraphInvalidError
from orchestrator.core.orchestration_loop import LoopTerminal, run_task_graph
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus


def node(task_id, deps=(), status=TaskStatus.PLANNED, priority=10):
    return TaskNode(
        task_id=task_id,
        title=task_id,
        role="worker",
        status=status,
        dependencies=tuple(deps),
        priority=priority,
    )


def graph(*tasks):
    return TaskGraph(graph_id="G-LOOP", version="1.0", tasks=tuple(tasks))


def review_to_completed(task):
    return replace(task, status=TaskStatus.COMPLETED)


def execute_to_review(task):
    return replace(task, status=TaskStatus.REVIEW)


def test_loop_executes_all_dependency_waves_until_complete():
    executed = []

    def execute(task):
        executed.append(task.task_id)
        assert task.status is TaskStatus.READY
        return replace(task, status=TaskStatus.REVIEW)

    result = run_task_graph(
        graph(
            node("T-01"),
            node("T-02", ("T-01",)),
            node("T-03"),
        ),
        execute,
        review_to_completed,
    )

    assert result.terminal is LoopTerminal.COMPLETED
    assert executed == ["T-01", "T-03", "T-02"]
    assert len(result.rounds) == 2
    assert result.graph.by_id["T-02"].status is TaskStatus.COMPLETED


def test_loop_waits_for_review_when_reviewer_is_not_configured():
    result = run_task_graph(graph(node("T-01")), execute_to_review)

    assert result.terminal is LoopTerminal.WAITING_FOR_REVIEW
    assert result.graph.by_id["T-01"].status is TaskStatus.REVIEW


def test_loop_waits_for_human_and_does_not_run_dependent_after_failure():
    executed = []

    def execute(task):
        executed.append(task.task_id)
        return replace(task, status=TaskStatus.FAILED)

    result = run_task_graph(
        graph(node("T-01"), node("T-02", ("T-01",))),
        execute,
        review_to_completed,
    )

    assert result.terminal is LoopTerminal.WAITING_FOR_HUMAN
    assert executed == ["T-01"]
    assert result.graph.by_id["T-02"].status is TaskStatus.WAITING


def test_loop_stops_at_max_rounds_for_repeated_revision():
    def revise_forever(task):
        return replace(task, status=TaskStatus.READY)

    result = run_task_graph(
        graph(node("T-01")),
        execute_to_review,
        revise_forever,
        max_rounds=2,
    )

    assert result.terminal is LoopTerminal.MAX_ROUNDS
    assert len(result.rounds) == 2


def test_loop_detects_executor_without_progress():
    def no_progress(task):
        return task

    result = run_task_graph(graph(node("T-01")), no_progress)

    assert result.terminal is LoopTerminal.STALLED


def test_loop_rejects_executor_returning_another_task():
    def wrong_task(task):
        return replace(task, task_id="T-OTHER", status=TaskStatus.REVIEW)

    with pytest.raises(LoopContractError) as error:
        run_task_graph(graph(node("T-01")), wrong_task)

    assert error.value.code == "LOOP_CONTRACT_VIOLATION"


def test_loop_rejects_invalid_graph_before_promoting_tasks():
    with pytest.raises(TaskGraphInvalidError):
        run_task_graph(
            graph(node("T-01", ("MISSING",))),
            execute_to_review,
        )
