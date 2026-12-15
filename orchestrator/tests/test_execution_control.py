from dataclasses import replace

import pytest

from orchestrator.core.errors import TaskGraphInvalidError
from orchestrator.core.events import EventJournal, EventType
from orchestrator.core.execution_control import (
    ExecutionController,
    ExecutionTerminal,
    RunControlState,
)
from orchestrator.core.run_records import RunRecorder
from orchestrator.core.state_machine import TransitionEvent, transition_task
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus


def node(task_id, deps=(), skip_condition=""):
    return TaskNode(
        task_id=task_id,
        title=task_id,
        role="developer",
        dependencies=tuple(deps),
        skip_condition=skip_condition,
    )


def graph(*tasks):
    return TaskGraph(graph_id="G-CONTROL", version="1.0", tasks=tuple(tasks))


def execute_to_review(task):
    return replace(task, status=TaskStatus.REVIEW)


def approve(task):
    return transition_task(task, TransitionEvent.APPROVE)


def test_pause_prevents_dispatch_and_resume_continues():
    executed = []

    def execute(task):
        executed.append(task.task_id)
        return execute_to_review(task)

    controller = ExecutionController(
        run_id="R-PAUSE",
        graph=graph(node("T-01"), node("T-02", ("T-01",))),
        execute=execute,
        review=approve,
    )
    controller.start()
    controller.pause(operator="p1", reason="人工核对")

    paused = controller.advance()
    assert paused.dispatched_task_ids == ()
    assert executed == []
    assert controller.state is RunControlState.PAUSED

    controller.resume(operator="p1")
    completed = controller.advance()

    assert completed.terminal is ExecutionTerminal.COMPLETED
    assert executed == ["T-01", "T-02"]


def test_batch_execute_dispatches_independent_parallel_frontier():
    batches = []

    def execute_batch(tasks):
        batches.append(tuple(task.task_id for task in tasks))
        return {
            task.task_id: replace(task, status=TaskStatus.REVIEW)
            for task in tasks
        }

    controller = ExecutionController(
        run_id="R-BATCH",
        graph=graph(node("T-01"), node("T-02")),
        execute=lambda task: replace(task, status=TaskStatus.REVIEW),
        batch_execute=execute_batch,
        review=approve,
    )

    result = controller.run()

    assert result.terminal is ExecutionTerminal.COMPLETED
    assert batches == [("T-01", "T-02")]


def test_review_dependency_blocks_downstream_until_review_passes():
    executed = []

    def execute(task):
        executed.append(task.task_id)
        if task.task_id == "T-IMPLEMENT":
            return replace(task, status=TaskStatus.REVIEW)
        return replace(task, status=TaskStatus.REVIEW)

    controller = ExecutionController(
        run_id="R-REVIEW",
        graph=graph(
            node("T-IMPLEMENT"),
            node("T-REVIEW", ("T-IMPLEMENT",)),
            node("T-DEPLOY", ("T-REVIEW",)),
        ),
        execute=execute,
        review=None,
    )
    controller.start()
    result = controller.advance()

    assert result.terminal is ExecutionTerminal.WAITING_FOR_REVIEW
    assert executed == ["T-IMPLEMENT"]
    assert controller.graph.by_id["T-DEPLOY"].status is TaskStatus.WAITING


def test_conditional_skip_unblocks_a_join():
    executed = []

    def execute(task):
        executed.append(task.task_id)
        return execute_to_review(task)

    controller = ExecutionController(
        run_id="R-SKIP",
        graph=graph(
            node("T-BASE"),
            node("T-OPTIONAL", ("T-BASE",), skip_condition="feature-off"),
            node("T-JOIN", ("T-BASE", "T-OPTIONAL")),
        ),
        execute=execute,
        review=approve,
        skip_evaluator=lambda task, context: task.skip_condition == "feature-off",
    )

    result = controller.run()

    assert result.terminal is ExecutionTerminal.COMPLETED
    assert executed == ["T-BASE", "T-JOIN"]
    assert controller.graph.by_id["T-OPTIONAL"].status is TaskStatus.SKIPPED
    assert controller.graph.by_id["T-JOIN"].status is TaskStatus.COMPLETED


def test_bounded_rework_stops_and_waits_for_human():
    execute_calls = []
    review_calls = []

    def execute(task):
        execute_calls.append(task.task_id)
        return execute_to_review(task)

    def request_changes(task):
        review_calls.append(task.task_id)
        return transition_task(task, TransitionEvent.REQUEST_CHANGES)

    controller = ExecutionController(
        run_id="R-REWORK",
        graph=graph(node("T-01")),
        execute=execute,
        review=request_changes,
        max_rework_per_task=2,
    )

    result = controller.run()

    assert result.terminal is ExecutionTerminal.WAITING_FOR_HUMAN
    assert result.reason == "REWORK_LIMIT:T-01"
    assert len(execute_calls) == 2
    assert len(review_calls) == 2


def test_retry_creates_a_new_attempt_and_is_recorded():
    journal = EventJournal()
    recorder = RunRecorder(journal)
    calls = []

    def execute(task):
        calls.append(task.task_id)
        if len(calls) == 1:
            return replace(task, status=TaskStatus.FAILED)
        return replace(task, status=TaskStatus.REVIEW)

    controller = ExecutionController(
        run_id="R-RETRY",
        graph=graph(node("T-01")),
        execute=execute,
        review=approve,
        journal=journal,
        recorder=recorder,
        record_attempts=True,
    )
    controller.start()
    first = controller.advance()

    assert first.terminal is ExecutionTerminal.WAITING_FOR_HUMAN
    controller.retry("T-01", operator="p1", reason="人工确认后重试")
    final = controller.advance()

    run = recorder.get_run("R-RETRY")
    assert final.terminal is ExecutionTerminal.COMPLETED
    assert [attempt.attempt_no for attempt in run.node_runs] == [1, 2]
    assert [attempt.outcome.value for attempt in run.node_runs] == [
        "FAILED",
        "SUCCEEDED",
    ]


def test_checkpoint_restore_and_human_approval_are_traceable():
    journal = EventJournal()
    controller = ExecutionController(
        run_id="R-CHECKPOINT",
        graph=graph(node("T-01")),
        execute=execute_to_review,
        review=None,
        journal=journal,
    )
    controller.start()
    first = controller.advance()
    checkpoint = controller.checkpoint(operator="p1", label="review-pending")

    controller.cancel("T-01", operator="p1", reason="恢复演练")
    assert controller.graph.by_id["T-01"].status is TaskStatus.CANCELLED

    controller.restore(checkpoint.checkpoint_id, operator="p1")
    approved = controller.approve(
        "T-01",
        operator="human-reviewer",
        evidence_refs=("artifact://code/T-01.py",),
        comment="证据已核对",
    )

    assert first.terminal is ExecutionTerminal.WAITING_FOR_REVIEW
    assert controller.graph.by_id["T-01"].status is TaskStatus.COMPLETED
    assert approved.operation == "APPROVE"
    event_types = [event.event_type for event in journal.list_for_run("R-CHECKPOINT")]
    assert EventType.CHECKPOINT_CREATED in event_types
    assert EventType.CHECKPOINT_RESTORED in event_types
    approval_event = next(
        event
        for event in journal.list_for_run("R-CHECKPOINT")
        if event.event_type is EventType.HUMAN_APPROVAL_RECORDED
    )
    assert approval_event.operator == "human-reviewer"
    assert approval_event.operation_result == "SUCCESS"
    assert approval_event.evidence_refs == ("artifact://code/T-01.py",)


def test_invalid_dependency_blocks_start():
    controller = ExecutionController(
        run_id="R-BAD",
        graph=graph(node("T-01", ("MISSING",))),
        execute=execute_to_review,
    )

    with pytest.raises(TaskGraphInvalidError):
        controller.start()

    assert controller.state is RunControlState.IDLE
