import pytest

from orchestrator.core.errors import TaskGraphInvalidError
from orchestrator.core.scheduler import schedule
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus


def task(task_id, deps=(), status=TaskStatus.PLANNED, priority=100):
    return TaskNode(
        task_id=task_id,
        title=task_id,
        role="backend",
        status=status,
        dependencies=tuple(deps),
        priority=priority,
    )


def graph(*tasks):
    return TaskGraph(graph_id="G-001", version="1.0", tasks=tuple(tasks))


def test_empty_graph_returns_empty_schedule():
    result = schedule(graph())

    assert result.ordered_task_ids == ()
    assert result.runnable_task_ids == ()
    assert result.blocked_reasons == {}


def test_only_ready_tasks_without_unfinished_dependencies_are_runnable():
    result = schedule(
        graph(
            task("T-01", status=TaskStatus.READY),
            task("T-02", status=TaskStatus.PLANNED),
        )
    )

    assert result.runnable_task_ids == ("T-01",)
    assert result.blocked_reasons["T-02"] == ("STATUS_NOT_READY",)


def test_dependency_must_be_completed_before_task_becomes_runnable():
    waiting = schedule(
        graph(
            task("T-01", status=TaskStatus.RUNNING),
            task("T-02", ("T-01",), status=TaskStatus.READY),
        )
    )
    ready = schedule(
        graph(
            task("T-01", status=TaskStatus.COMPLETED),
            task("T-02", ("T-01",), status=TaskStatus.READY),
        )
    )

    assert waiting.runnable_task_ids == ()
    assert waiting.blocked_reasons["T-02"] == ("DEPENDENCY_NOT_COMPLETED:T-01",)
    assert ready.runnable_task_ids == ("T-02",)


def test_ready_tasks_are_sorted_by_priority_then_input_order():
    result = schedule(
        graph(
            task("T-01", status=TaskStatus.READY, priority=50),
            task("T-02", status=TaskStatus.READY, priority=10),
            task("T-03", status=TaskStatus.READY, priority=10),
        )
    )

    assert result.runnable_task_ids == ("T-02", "T-03", "T-01")


def test_invalid_graph_is_rejected_before_scheduling():
    with pytest.raises(TaskGraphInvalidError):
        schedule(
            graph(
                task("T-01", ("T-02",)),
                task("T-02", ("T-01",)),
            )
        )
