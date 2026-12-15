"""Thread-safe append-only runtime event journal."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Protocol


class EventType(str, Enum):
    RUN_STARTED = "RUN_STARTED"
    RUN_COMPLETED = "RUN_COMPLETED"
    RUN_FAILED = "RUN_FAILED"
    RUN_CANCELLED = "RUN_CANCELLED"
    NODE_STARTED = "NODE_STARTED"
    NODE_FINISHED = "NODE_FINISHED"
    TASK_TRANSITION = "TASK_TRANSITION"
    REVIEW_STARTED = "REVIEW_STARTED"
    REVIEW_OPINION = "REVIEW_OPINION"
    REVIEW_CONSENSUS = "REVIEW_CONSENSUS"
    RUN_PAUSED = "RUN_PAUSED"
    RUN_RESUMED = "RUN_RESUMED"
    NODE_SKIPPED = "NODE_SKIPPED"
    NODE_RETRIED = "NODE_RETRIED"
    REWORK_LIMIT_REACHED = "REWORK_LIMIT_REACHED"
    HUMAN_APPROVAL_RECORDED = "HUMAN_APPROVAL_RECORDED"
    CHECKPOINT_CREATED = "CHECKPOINT_CREATED"
    CHECKPOINT_RESTORED = "CHECKPOINT_RESTORED"
    CONTROL_OPERATION = "CONTROL_OPERATION"


@dataclass(frozen=True)
class RuntimeEvent:
    event_id: str
    run_id: str
    sequence: int
    event_type: EventType
    timestamp: str
    task_id: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    state: str | None = None
    evidence_refs: tuple[str, ...] = ()
    operator: str | None = None
    operation_result: str | None = None


class EventStore(Protocol):
    """P6 persistence boundary for append-only runtime events."""

    def append_event(self, event: RuntimeEvent) -> None: ...

    def list_events(self, run_id: str) -> tuple[RuntimeEvent, ...]: ...


class EventJournal:
    def __init__(self, store: EventStore | None = None) -> None:
        self._events: dict[str, list[RuntimeEvent]] = {}
        self._sequence: dict[str, int] = {}
        self._lock = threading.Lock()
        self.store = store

    def emit(
        self,
        run_id: str,
        event_type: EventType,
        *,
        task_id: str | None = None,
        payload: dict[str, Any] | None = None,
        state: str | None = None,
        evidence_refs: tuple[str, ...] = (),
        operator: str | None = None,
        operation_result: str | None = None,
    ) -> RuntimeEvent:
        if not run_id.strip():
            raise ValueError("run_id 不能为空")
        with self._lock:
            sequence = self._sequence.get(run_id, 0) + 1
            self._sequence[run_id] = sequence
            event = RuntimeEvent(
                event_id=f"{run_id}-{sequence:06d}",
                run_id=run_id,
                sequence=sequence,
                event_type=event_type,
                timestamp=datetime.now(timezone.utc).isoformat(),
                task_id=task_id,
                payload=dict(payload or {}),
                state=state,
                evidence_refs=tuple(evidence_refs),
                operator=operator,
                operation_result=operation_result,
            )
            self._events.setdefault(run_id, []).append(event)
            if self.store is not None:
                self.store.append_event(event)
            return event

    def list_for_run(self, run_id: str) -> tuple[RuntimeEvent, ...]:
        with self._lock:
            return tuple(self._events.get(run_id, ()))
