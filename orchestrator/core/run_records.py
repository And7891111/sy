"""In-memory run and node-attempt records linked to runtime events."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Protocol

from orchestrator.core.errors import OrchestratorError
from orchestrator.core.events import EventJournal, EventType


class RunOutcome(str, Enum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class NodeOutcome(str, Enum):
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class NodeRunRecord:
    run_id: str
    task_id: str
    attempt_no: int
    input_snapshot: dict[str, Any]
    started_at: str
    outcome: NodeOutcome | None = None
    finished_at: str | None = None
    result: dict[str, Any] | None = None
    error: dict[str, Any] | None = None

    @property
    def node_id(self) -> str:
        """Compatibility alias used by the shared audit identifiers."""
        return self.task_id


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    graph_id: str
    graph_version: str
    status: RunOutcome
    created_at: str
    template_id: str | None = None
    template_version: str | None = None
    spec_id: str | None = None
    spec_version: str | None = None
    finished_at: str | None = None
    node_runs: tuple[NodeRunRecord, ...] = field(default_factory=tuple)


class RunStore(Protocol):
    """P6 persistence boundary for run and node-record snapshots."""

    def save_run(self, run: RunRecord) -> None: ...

    def save_node_run(self, run_id: str, node: NodeRunRecord) -> None: ...

    def get_run(self, run_id: str) -> RunRecord | None: ...

    def list_node_runs(self, run_id: str) -> tuple[NodeRunRecord, ...]: ...


class RunRecorder:
    def __init__(
        self,
        journal: EventJournal,
        store: RunStore | None = None,
    ) -> None:
        self.journal = journal
        self.store = store
        self._runs: dict[str, RunRecord] = {}
        self._attempts: dict[tuple[str, str], int] = {}

    def start_run(
        self,
        run_id: str,
        graph_id: str,
        graph_version: str,
        *,
        template_id: str | None = None,
        template_version: str | None = None,
        spec_id: str | None = None,
        spec_version: str | None = None,
    ) -> RunRecord:
        if run_id in self._runs:
            raise OrchestratorError(
                f"运行编号已存在：{run_id}",
                {"run_id": run_id},
                code="DUPLICATE_RUN_ID",
                http_status=409,
            )
        record = RunRecord(
            run_id=run_id,
            graph_id=graph_id,
            graph_version=graph_version,
            status=RunOutcome.RUNNING,
            created_at=_now(),
            template_id=template_id,
            template_version=template_version,
            spec_id=spec_id,
            spec_version=spec_version,
        )
        self._runs[run_id] = record
        if self.store is not None:
            self.store.save_run(record)
        self.journal.emit(
            run_id,
            EventType.RUN_STARTED,
            payload={
                "graph_id": graph_id,
                "graph_version": graph_version,
                "template_id": template_id,
                "template_version": template_version,
                "spec_id": spec_id,
                "spec_version": spec_version,
            },
        )
        return record

    def start_node(
        self,
        run_id: str,
        task_id: str,
        input_snapshot: dict[str, Any],
    ) -> NodeRunRecord:
        run = self._require_running(run_id)
        key = (run_id, task_id)
        attempt_no = self._attempts.get(key, 0) + 1
        self._attempts[key] = attempt_no
        node = NodeRunRecord(
            run_id=run_id,
            task_id=task_id,
            attempt_no=attempt_no,
            input_snapshot=dict(input_snapshot),
            started_at=_now(),
        )
        self._runs[run_id] = replace(
            run,
            node_runs=(*run.node_runs, node),
        )
        if self.store is not None:
            self.store.save_run(self._runs[run_id])
            self.store.save_node_run(run_id, node)
        self.journal.emit(
            run_id,
            EventType.NODE_STARTED,
            task_id=task_id,
            payload={"attempt_no": attempt_no},
        )
        return node

    def finish_node(
        self,
        run_id: str,
        task_id: str,
        attempt_no: int,
        outcome: NodeOutcome,
        *,
        result: dict[str, Any] | None = None,
        error: dict[str, Any] | None = None,
    ) -> NodeRunRecord:
        run = self._require_running(run_id)
        node = next(
            (
                item
                for item in run.node_runs
                if item.task_id == task_id and item.attempt_no == attempt_no
            ),
            None,
        )
        if node is None:
            raise OrchestratorError(
                "找不到节点运行记录",
                {"run_id": run_id, "task_id": task_id, "attempt_no": attempt_no},
                code="NODE_RUN_NOT_FOUND",
                http_status=404,
            )
        if node.outcome is not None:
            raise OrchestratorError(
                "节点尝试已经结束",
                {"run_id": run_id, "task_id": task_id, "attempt_no": attempt_no},
                code="NODE_ALREADY_FINISHED",
                http_status=409,
            )
        finished_node = replace(
            node,
            outcome=outcome,
            finished_at=_now(),
            result=dict(result) if result is not None else None,
            error=dict(error) if error is not None else None,
        )
        run = replace(
            run,
            node_runs=tuple(
                finished_node
                if item.task_id == task_id and item.attempt_no == attempt_no
                else item
                for item in run.node_runs
            ),
        )
        self._runs[run_id] = run
        if self.store is not None:
            self.store.save_run(run)
            self.store.save_node_run(run_id, finished_node)
        self.journal.emit(
            run_id,
            EventType.NODE_FINISHED,
            task_id=task_id,
            payload={
                "attempt_no": attempt_no,
                "outcome": outcome.value,
            },
        )
        return finished_node

    def finish_run(self, run_id: str, outcome: RunOutcome) -> RunRecord:
        run = self._runs.get(run_id)
        if run is None:
            raise OrchestratorError(
                "找不到运行记录",
                {"run_id": run_id},
                code="RUN_NOT_FOUND",
                http_status=404,
            )
        if run.status is not RunOutcome.RUNNING:
            raise OrchestratorError(
                "运行已经结束",
                {"run_id": run_id, "status": run.status.value},
                code="RUN_ALREADY_FINISHED",
                http_status=409,
            )
        active = [
            node.task_id
            for node in run.node_runs
            if node.outcome is None
        ]
        if active:
            raise OrchestratorError(
                "仍有未结束的节点尝试",
                {"run_id": run_id, "task_ids": active},
                code="RUN_HAS_ACTIVE_NODES",
                http_status=409,
            )
        run = replace(
            run,
            status=outcome,
            finished_at=_now(),
        )
        self._runs[run_id] = run
        if self.store is not None:
            self.store.save_run(run)
        event_type = {
            RunOutcome.COMPLETED: EventType.RUN_COMPLETED,
            RunOutcome.FAILED: EventType.RUN_FAILED,
            RunOutcome.CANCELLED: EventType.RUN_CANCELLED,
            RunOutcome.RUNNING: EventType.RUN_STARTED,
        }[outcome]
        self.journal.emit(run_id, event_type)
        return run

    def get_run(self, run_id: str) -> RunRecord:
        run = self._runs.get(run_id)
        if run is None:
            raise OrchestratorError(
                "找不到运行记录",
                {"run_id": run_id},
                code="RUN_NOT_FOUND",
                http_status=404,
            )
        return run

    def _require_running(self, run_id: str) -> RunRecord:
        run = self.get_run(run_id)
        if run.status is not RunOutcome.RUNNING:
            raise OrchestratorError(
                "运行已经结束",
                {"run_id": run_id, "status": run.status.value},
                code="RUN_ALREADY_FINISHED",
                http_status=409,
            )
        return run
