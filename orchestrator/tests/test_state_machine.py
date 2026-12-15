import pytest

from orchestrator.core.errors import InvalidTransitionError
from orchestrator.core.state_machine import TransitionEvent, transition_task
from orchestrator.core.task_graph import TaskNode, TaskStatus


def task(status=TaskStatus.PLANNED):
    return TaskNode(
        task_id="T-01",
        title="Implement API",
        role="backend",
        status=status,
    )


def test_normal_lifecycle_reaches_completed():
    current = task()
    for event, expected in [
        (TransitionEvent.QUEUE, TaskStatus.WAITING),
        (TransitionEvent.MARK_READY, TaskStatus.READY),
        (TransitionEvent.START, TaskStatus.RUNNING),
        (TransitionEvent.SUBMIT_REVIEW, TaskStatus.REVIEW),
        (TransitionEvent.APPROVE, TaskStatus.COMPLETED),
    ]:
        current = transition_task(current, event)
        assert current.status is expected


def test_failed_task_can_retry_from_ready():
    failed = transition_task(
        task(TaskStatus.RUNNING),
        TransitionEvent.FAIL,
    )
    retried = transition_task(failed, TransitionEvent.RETRY)

    assert failed.status is TaskStatus.FAILED
    assert retried.status is TaskStatus.READY


def test_review_rejection_returns_task_to_ready():
    revised = transition_task(
        task(TaskStatus.REVIEW),
        TransitionEvent.REQUEST_CHANGES,
    )

    assert revised.status is TaskStatus.READY


def test_illegal_skip_is_rejected():
    with pytest.raises(InvalidTransitionError) as error:
        transition_task(task(), TransitionEvent.APPROVE)

    assert error.value.code == "INVALID_TASK_TRANSITION"
    assert error.value.details["task_id"] == "T-01"
    assert error.value.details["current_status"] == "PLANNED"
    assert error.value.details["event"] == "APPROVE"


def test_task_can_be_cancelled_from_non_terminal_state():
    cancelled = transition_task(task(), TransitionEvent.CANCEL)

    assert cancelled.status is TaskStatus.CANCELLED


def test_paused_task_can_resume_to_ready():
    paused = transition_task(task(TaskStatus.RUNNING), TransitionEvent.PAUSE)
    resumed = transition_task(paused, TransitionEvent.RESUME)

    assert paused.status is TaskStatus.PAUSED
    assert resumed.status is TaskStatus.READY


def test_completed_task_cannot_transition_again():
    with pytest.raises(InvalidTransitionError):
        transition_task(task(TaskStatus.COMPLETED), TransitionEvent.CANCEL)
