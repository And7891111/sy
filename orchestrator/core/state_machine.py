"""Explicit task lifecycle and control-state transitions."""

from __future__ import annotations

from dataclasses import replace
from enum import Enum

from orchestrator.core.errors import InvalidTransitionError
from orchestrator.core.task_graph import TaskNode, TaskStatus


class TransitionEvent(str, Enum):
    QUEUE = "QUEUE"
    MARK_READY = "MARK_READY"
    START = "START"
    SUBMIT_REVIEW = "SUBMIT_REVIEW"
    APPROVE = "APPROVE"
    FAIL = "FAIL"
    RETRY = "RETRY"
    REQUEST_CHANGES = "REQUEST_CHANGES"
    PAUSE = "PAUSE"
    RESUME = "RESUME"
    SKIP = "SKIP"
    CANCEL = "CANCEL"


TRANSITIONS: dict[TaskStatus, dict[TransitionEvent, TaskStatus]] = {
    TaskStatus.PLANNED: {
        TransitionEvent.QUEUE: TaskStatus.WAITING,
        TransitionEvent.CANCEL: TaskStatus.CANCELLED,
    },
    TaskStatus.WAITING: {
        TransitionEvent.MARK_READY: TaskStatus.READY,
        TransitionEvent.PAUSE: TaskStatus.PAUSED,
        TransitionEvent.SKIP: TaskStatus.SKIPPED,
        TransitionEvent.CANCEL: TaskStatus.CANCELLED,
    },
    TaskStatus.READY: {
        TransitionEvent.START: TaskStatus.RUNNING,
        TransitionEvent.PAUSE: TaskStatus.PAUSED,
        TransitionEvent.SKIP: TaskStatus.SKIPPED,
        TransitionEvent.CANCEL: TaskStatus.CANCELLED,
    },
    TaskStatus.RUNNING: {
        TransitionEvent.SUBMIT_REVIEW: TaskStatus.REVIEW,
        TransitionEvent.FAIL: TaskStatus.FAILED,
        TransitionEvent.PAUSE: TaskStatus.PAUSED,
        TransitionEvent.CANCEL: TaskStatus.CANCELLED,
    },
    TaskStatus.REVIEW: {
        TransitionEvent.APPROVE: TaskStatus.COMPLETED,
        TransitionEvent.REQUEST_CHANGES: TaskStatus.READY,
        TransitionEvent.CANCEL: TaskStatus.CANCELLED,
    },
    TaskStatus.FAILED: {
        TransitionEvent.RETRY: TaskStatus.READY,
        TransitionEvent.CANCEL: TaskStatus.CANCELLED,
    },
    TaskStatus.PAUSED: {
        TransitionEvent.RESUME: TaskStatus.READY,
        TransitionEvent.CANCEL: TaskStatus.CANCELLED,
    },
    TaskStatus.COMPLETED: {},
    TaskStatus.SKIPPED: {},
    TaskStatus.CANCELLED: {},
}


def allowed_events(status: TaskStatus) -> tuple[TransitionEvent, ...]:
    return tuple(TRANSITIONS[status])


def transition_task(
    task: TaskNode,
    event: TransitionEvent,
) -> TaskNode:
    next_status = TRANSITIONS[task.status].get(event)
    if next_status is None:
        raise InvalidTransitionError(
            f"任务 {task.task_id} 不能从 {task.status.value} 执行 {event.value}",
            {
                "task_id": task.task_id,
                "current_status": task.status.value,
                "event": event.value,
                "allowed_events": [
                    allowed.value for allowed in allowed_events(task.status)
                ],
            },
        )
    return replace(task, status=next_status)
