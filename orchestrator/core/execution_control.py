"""P1 execution control loop with pause, recovery, skip, and bounded rework."""

from __future__ import annotations

import copy
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any

from orchestrator.core.errors import LoopContractError, OrchestratorError
from orchestrator.core.events import EventJournal, EventType
from orchestrator.core.run_records import NodeOutcome, RunOutcome, RunRecorder
from orchestrator.core.scheduler import DEPENDENCY_SATISFIED_STATUSES, schedule
from orchestrator.core.state_machine import TransitionEvent, transition_task
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus, require_valid_graph
from orchestrator.core.versioning import RunVersionSnapshot


TaskTransform = Callable[[TaskNode], TaskNode]
BatchTransform = Callable[[tuple[TaskNode, ...]], Mapping[str, TaskNode]]
SkipEvaluator = Callable[[TaskNode, Mapping[str, Any]], bool]


class RunControlState(str, Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    WAITING_REVIEW = "WAITING_REVIEW"
    WAITING_HUMAN = "WAITING_HUMAN"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ExecutionTerminal(str, Enum):
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    WAITING_FOR_REVIEW = "WAITING_FOR_REVIEW"
    WAITING_FOR_HUMAN = "WAITING_FOR_HUMAN"
    BLOCKED = "BLOCKED"
    STALLED = "STALLED"
    MAX_ROUNDS = "MAX_ROUNDS"


@dataclass(frozen=True)
class ControlActionResult:
    run_id: str
    task_id: str | None
    operation: str
    accepted: bool
    state: RunControlState
    message: str = ""


@dataclass(frozen=True)
class ExecutionStepResult:
    terminal: ExecutionTerminal
    dispatched_task_ids: tuple[str, ...] = ()
    state: RunControlState = RunControlState.RUNNING
    reason: str = ""


@dataclass(frozen=True)
class ExecutionCheckpoint:
    checkpoint_id: str
    run_id: str
    graph: TaskGraph
    control_state: RunControlState
    rework_counts: tuple[tuple[str, int], ...]
    context: dict[str, Any] = field(default_factory=dict)
    label: str = ""
    created_by: str = ""
    created_at: str = ""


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
    callback: str,
) -> None:
    expected = replace(original, status=updated.status)
    if updated != expected or not isinstance(updated.status, TaskStatus):
        raise LoopContractError(
            f"{callback} 只能返回同一任务的新状态快照",
            {
                "task_id": original.task_id,
                "returned_task_id": updated.task_id,
                "callback": callback,
            },
        )


class ExecutionController:
    """Stateful control surface around an immutable graph snapshot."""

    def __init__(
        self,
        *,
        run_id: str,
        graph: TaskGraph,
        execute: TaskTransform,
        batch_execute: BatchTransform | None = None,
        review: TaskTransform | None = None,
        journal: EventJournal | None = None,
        recorder: RunRecorder | None = None,
        record_attempts: bool = False,
        snapshot: RunVersionSnapshot | None = None,
        skip_evaluator: SkipEvaluator | None = None,
        max_rework_per_task: int = 2,
        max_rounds: int = 100,
    ) -> None:
        if not run_id.strip():
            raise ValueError("run_id 不能为空")
        if max_rework_per_task < 1:
            raise ValueError("max_rework_per_task 必须大于或等于 1")
        if max_rounds < 1:
            raise ValueError("max_rounds 必须大于或等于 1")
        if record_attempts and recorder is None:
            raise ValueError("record_attempts=True 时必须提供 RunRecorder")
        self.run_id = run_id
        self.graph = graph
        self.execute = execute
        self.batch_execute = batch_execute
        self.review = review
        self.journal = journal or EventJournal()
        self.recorder = recorder
        self.record_attempts = record_attempts
        self.snapshot = snapshot
        self.skip_evaluator = skip_evaluator or (lambda task, context: False)
        self.max_rework_per_task = max_rework_per_task
        self.max_rounds = max_rounds
        self.state = RunControlState.IDLE
        self.context: dict[str, Any] = {
            "run_id": run_id,
            "graph_id": graph.graph_id,
            "graph_version": graph.version,
        }
        if snapshot is not None:
            self.context.update(
                {
                    "template_id": snapshot.template_id,
                    "template_version": snapshot.template_version,
                    "spec_id": snapshot.spec_id,
                    "spec_version": snapshot.spec_version,
                }
            )
        self._rework_counts: dict[str, int] = {}
        self._checkpoints: dict[str, ExecutionCheckpoint] = {}
        self._checkpoint_sequence = 0
        self._terminal: ExecutionTerminal | None = None

    def start(self) -> ControlActionResult:
        require_valid_graph(self.graph)
        if self.state is not RunControlState.IDLE:
            self._raise_state("start", {RunControlState.IDLE})
        if self.snapshot is not None and self.snapshot.run_id != self.run_id:
            raise OrchestratorError(
                "运行快照与控制器 run_id 不一致",
                {"run_id": self.run_id, "snapshot_run_id": self.snapshot.run_id},
                code="RUN_SNAPSHOT_MISMATCH",
                http_status=409,
            )
        if self.record_attempts and self.recorder is not None:
            self.recorder.start_run(
                self.run_id,
                self.graph.graph_id,
                self.graph.version,
                template_id=self.snapshot.template_id if self.snapshot else None,
                template_version=(
                    self.snapshot.template_version if self.snapshot else None
                ),
                spec_id=self.snapshot.spec_id if self.snapshot else None,
                spec_version=self.snapshot.spec_version if self.snapshot else None,
            )
        self.state = RunControlState.RUNNING
        self._promote_ready_tasks()
        self._emit(
            EventType.CONTROL_OPERATION,
            operator="p1-orchestrator",
            state=self.state,
            payload={"operation": "START"},
            operation_result="SUCCESS",
        )
        return self._result("START")

    def run(self) -> ExecutionStepResult:
        if self.state is RunControlState.IDLE:
            self.start()
        return self.advance()

    def advance(self) -> ExecutionStepResult:
        if self.state is RunControlState.PAUSED:
            return ExecutionStepResult(
                ExecutionTerminal.PAUSED,
                state=self.state,
                reason="运行已暂停",
            )
        if self.state in {
            RunControlState.WAITING_REVIEW,
            RunControlState.WAITING_HUMAN,
            RunControlState.COMPLETED,
            RunControlState.FAILED,
        }:
            return self._terminal_result()
        if self.state is RunControlState.IDLE:
            raise OrchestratorError(
                "运行尚未启动",
                {"run_id": self.run_id},
                code="RUN_NOT_STARTED",
                http_status=409,
            )

        dispatched: list[str] = []
        for round_no in range(1, self.max_rounds + 1):
            if self.state is not RunControlState.RUNNING:
                return self._terminal_result(dispatched)
            self._promote_ready_tasks()
            schedule_result = schedule(self.graph)
            if not schedule_result.runnable_task_ids:
                return self._settle_terminal(dispatched)

            runnable_ids = schedule_result.runnable_task_ids
            if self.batch_execute is not None:
                runnable_tasks = tuple(self.graph.by_id[item] for item in runnable_ids)
                updates = self._execute_batch(runnable_tasks)
                progressed = False
                for task_id in runnable_ids:
                    if self.state is not RunControlState.RUNNING:
                        return self._terminal_result(dispatched)
                    task = self.graph.by_id[task_id]
                    progressed = (
                        self._apply_execution_result(task, updates[task_id])
                        or progressed
                    )
                    dispatched.append(task_id)
                if not progressed:
                    self.state = RunControlState.WAITING_HUMAN
                    self._terminal = ExecutionTerminal.WAITING_FOR_HUMAN
                    return self._terminal_result(dispatched)
                self._promote_ready_tasks()
                continue

            wave_progressed = False
            for task_id in runnable_ids:
                if self.state is not RunControlState.RUNNING:
                    return self._terminal_result(dispatched)
                task = self.graph.by_id[task_id]
                updated = self._execute_task(task)
                task_progressed = self._apply_execution_result(task, updated)
                wave_progressed = wave_progressed or task_progressed
                dispatched.append(task_id)
                if self.state is not RunControlState.RUNNING:
                    return self._terminal_result(dispatched)
            if not wave_progressed:
                self.state = RunControlState.WAITING_HUMAN
                self._terminal = ExecutionTerminal.STALLED
                return self._terminal_result(dispatched)
            self._promote_ready_tasks()

        self.state = RunControlState.WAITING_HUMAN
        self._terminal = ExecutionTerminal.MAX_ROUNDS
        return self._terminal_result(dispatched)

    def pause(self, *, operator: str, reason: str = "") -> ControlActionResult:
        self._require_state("pause", {RunControlState.RUNNING})
        self.state = RunControlState.PAUSED
        self._emit(
            EventType.RUN_PAUSED,
            operator=operator,
            state=self.state,
            payload={"reason": reason},
            operation_result="SUCCESS",
        )
        return self._result("PAUSE")

    def resume(self, *, operator: str) -> ControlActionResult:
        self._require_state("resume", {RunControlState.PAUSED})
        self.state = RunControlState.RUNNING
        self._emit(
            EventType.RUN_RESUMED,
            operator=operator,
            state=self.state,
            operation_result="SUCCESS",
        )
        return self._result("RESUME")

    def retry(
        self,
        task_id: str,
        *,
        operator: str,
        reason: str = "",
    ) -> ControlActionResult:
        self._require_state(
            "retry",
            {
                RunControlState.WAITING_HUMAN,
                RunControlState.RUNNING,
            },
        )
        task = self._task(task_id)
        if task.status is not TaskStatus.FAILED:
            raise OrchestratorError(
                "只有 FAILED 任务可以重试",
                {"run_id": self.run_id, "task_id": task_id, "status": task.status.value},
                code="TASK_NOT_RETRYABLE",
                http_status=409,
            )
        updated = transition_task(task, TransitionEvent.RETRY)
        self.graph = _replace_task(self.graph, updated)
        self.state = RunControlState.RUNNING
        self._terminal = None
        self._emit_transition(task, updated, operator=operator)
        self._emit(
            EventType.NODE_RETRIED,
            task_id=task_id,
            operator=operator,
            state=self.state,
            payload={"reason": reason},
            operation_result="SUCCESS",
        )
        return self._result("RETRY", task_id)

    def approve(
        self,
        task_id: str,
        *,
        operator: str,
        evidence_refs: tuple[str, ...] = (),
        comment: str = "",
    ) -> ControlActionResult:
        task = self._task(task_id)
        if task.status is not TaskStatus.REVIEW:
            raise OrchestratorError(
                "只有 REVIEW 任务可以人工批准",
                {"run_id": self.run_id, "task_id": task_id, "status": task.status.value},
                code="TASK_NOT_APPROVABLE",
                http_status=409,
            )
        updated = transition_task(task, TransitionEvent.APPROVE)
        self.graph = _replace_task(self.graph, updated)
        self.state = RunControlState.RUNNING
        self._terminal = None
        self._emit_transition(task, updated, operator=operator)
        self._emit(
            EventType.HUMAN_APPROVAL_RECORDED,
            task_id=task_id,
            operator=operator,
            state=self.state,
            evidence_refs=evidence_refs,
            payload={"comment": comment},
            operation_result="SUCCESS",
        )
        return self._result("APPROVE", task_id)

    def cancel(
        self,
        task_id: str,
        *,
        operator: str,
        reason: str = "",
    ) -> ControlActionResult:
        task = self._task(task_id)
        updated = transition_task(task, TransitionEvent.CANCEL)
        self.graph = _replace_task(self.graph, updated)
        self._emit_transition(task, updated, operator=operator)
        return self._result("CANCEL", task_id, reason or "任务已取消")

    def checkpoint(
        self,
        *,
        operator: str,
        label: str = "",
    ) -> ExecutionCheckpoint:
        self._require_state(
            "checkpoint",
            {
                RunControlState.RUNNING,
                RunControlState.PAUSED,
                RunControlState.WAITING_REVIEW,
                RunControlState.WAITING_HUMAN,
            },
        )
        self._checkpoint_sequence += 1
        checkpoint = ExecutionCheckpoint(
            checkpoint_id=f"CP-{self.run_id}-{self._checkpoint_sequence:03d}",
            run_id=self.run_id,
            graph=copy.deepcopy(self.graph),
            control_state=self.state,
            rework_counts=tuple(sorted(self._rework_counts.items())),
            context=copy.deepcopy(self.context),
            label=label,
            created_by=operator,
            created_at=_utc_now(),
        )
        self._checkpoints[checkpoint.checkpoint_id] = checkpoint
        self._emit(
            EventType.CHECKPOINT_CREATED,
            operator=operator,
            state=self.state,
            payload={"checkpoint_id": checkpoint.checkpoint_id, "label": label},
            operation_result="SUCCESS",
        )
        return checkpoint

    def restore(
        self,
        checkpoint_id: str,
        *,
        operator: str,
    ) -> ControlActionResult:
        checkpoint = self._checkpoints.get(checkpoint_id)
        if checkpoint is None:
            raise OrchestratorError(
                "找不到检查点",
                {"run_id": self.run_id, "checkpoint_id": checkpoint_id},
                code="CHECKPOINT_NOT_FOUND",
                http_status=404,
            )
        self.graph = copy.deepcopy(checkpoint.graph)
        self.state = checkpoint.control_state
        self._rework_counts = dict(checkpoint.rework_counts)
        self.context = copy.deepcopy(checkpoint.context)
        self._terminal = None
        self._emit(
            EventType.CHECKPOINT_RESTORED,
            operator=operator,
            state=self.state,
            payload={
                "checkpoint_id": checkpoint_id,
                "checkpoint_state": checkpoint.control_state.value,
            },
            operation_result="SUCCESS",
        )
        return self._result("RESTORE")

    def _execute_task(self, task: TaskNode) -> TaskNode:
        attempt = None
        if self.record_attempts and self.recorder is not None:
            attempt = self.recorder.start_node(
                self.run_id,
                task.task_id,
                self._input_snapshot(task),
            )
        try:
            updated = self.execute(task)
            _validate_callback_result(task, updated, "execute")
        except Exception as exc:
            if attempt is not None and self.recorder is not None:
                self.recorder.finish_node(
                    self.run_id,
                    task.task_id,
                    attempt.attempt_no,
                    NodeOutcome.FAILED,
                    error={"type": type(exc).__name__, "message": str(exc)},
                )
            raise
        if attempt is not None and self.recorder is not None:
            outcome = (
                NodeOutcome.FAILED
                if updated.status is TaskStatus.FAILED
                else NodeOutcome.SUCCEEDED
            )
            self.recorder.finish_node(
                self.run_id,
                task.task_id,
                attempt.attempt_no,
                outcome,
                result={"status": updated.status.value},
            )
        return updated

    def _execute_batch(
        self,
        tasks: tuple[TaskNode, ...],
    ) -> Mapping[str, TaskNode]:
        attempts = {}
        if self.record_attempts and self.recorder is not None:
            attempts = {
                task.task_id: self.recorder.start_node(
                    self.run_id,
                    task.task_id,
                    self._input_snapshot(task),
                )
                for task in tasks
            }
        try:
            updates = dict(self.batch_execute(tasks))  # type: ignore[misc]
        except Exception as exc:
            if self.recorder is not None:
                for task in tasks:
                    attempt = attempts.get(task.task_id)
                    if attempt is not None:
                        self.recorder.finish_node(
                            self.run_id,
                            task.task_id,
                            attempt.attempt_no,
                            NodeOutcome.FAILED,
                            error={"type": type(exc).__name__, "message": str(exc)},
                        )
            raise
        expected_ids = {task.task_id for task in tasks}
        if set(updates) != expected_ids:
            self._fail_batch_attempts(
                tasks,
                attempts,
                "BATCH_RESULT_KEYS_INVALID",
                "batch_execute 返回任务集合不匹配",
            )
            raise LoopContractError(
                "batch_execute 必须且只能返回本批全部任务",
                {
                    "expected_task_ids": sorted(expected_ids),
                    "returned_task_ids": sorted(updates),
                },
            )
        for task in tasks:
            try:
                _validate_callback_result(
                    task,
                    updates[task.task_id],
                    "batch_execute",
                )
            except Exception as exc:
                self._fail_batch_attempts(
                    tasks,
                    attempts,
                    "BATCH_RESULT_INVALID",
                    str(exc),
                )
                raise

        for task in tasks:
            attempt = attempts.get(task.task_id)
            if attempt is not None and self.recorder is not None:
                updated = updates[task.task_id]
                self.recorder.finish_node(
                    self.run_id,
                    task.task_id,
                    attempt.attempt_no,
                    (
                        NodeOutcome.FAILED
                        if updated.status is TaskStatus.FAILED
                        else NodeOutcome.SUCCEEDED
                    ),
                    result={"status": updated.status.value},
                )
        return updates

    def _fail_batch_attempts(
        self,
        tasks: tuple[TaskNode, ...],
        attempts: Mapping[str, Any],
        code: str,
        message: str,
    ) -> None:
        if self.recorder is None:
            return
        for task in tasks:
            attempt = attempts.get(task.task_id)
            if attempt is None:
                continue
            self.recorder.finish_node(
                self.run_id,
                task.task_id,
                attempt.attempt_no,
                NodeOutcome.FAILED,
                error={"code": code, "message": message},
            )

    def _apply_execution_result(
        self,
        task: TaskNode,
        updated: TaskNode,
    ) -> bool:
        _validate_callback_result(task, updated, "execute")
        progressed = updated.status is not task.status
        self.graph = _replace_task(self.graph, updated)
        if updated.status is not TaskStatus.REVIEW or self.review is None:
            return progressed

        final = self.review(updated)
        _validate_callback_result(updated, final, "review")
        if final.status is TaskStatus.READY:
            rework_count = self._rework_counts.get(task.task_id, 0) + 1
            self._rework_counts[task.task_id] = rework_count
            if rework_count >= self.max_rework_per_task:
                self.graph = _replace_task(self.graph, final)
                self.state = RunControlState.WAITING_HUMAN
                self._terminal = ExecutionTerminal.WAITING_FOR_HUMAN
                self._emit(
                    EventType.REWORK_LIMIT_REACHED,
                    task_id=task.task_id,
                    state=self.state,
                    payload={
                        "rework_count": rework_count,
                        "max_rework_per_task": self.max_rework_per_task,
                    },
                    operation_result="WAITING_HUMAN",
                )
                return True
        self.graph = _replace_task(self.graph, final)
        return progressed or final.status is not updated.status

    def _promote_ready_tasks(self) -> None:
        changed = True
        while changed:
            changed = False
            for task in tuple(self.graph.tasks):
                if task.status is TaskStatus.PLANNED:
                    updated = transition_task(task, TransitionEvent.QUEUE)
                    self.graph = _replace_task(self.graph, updated)
                    self._emit_transition(task, updated, operator="p1-orchestrator")
                    changed = True

            by_id = self.graph.by_id
            for task_id, task in tuple(by_id.items()):
                if task.status is not TaskStatus.WAITING:
                    continue
                if not all(
                    by_id[dependency].status in DEPENDENCY_SATISFIED_STATUSES
                    for dependency in task.dependencies
                ):
                    continue
                if task.skip_condition and self.skip_evaluator(task, self.context):
                    updated = transition_task(task, TransitionEvent.SKIP)
                    self.graph = _replace_task(self.graph, updated)
                    self._emit(
                        EventType.NODE_SKIPPED,
                        task_id=task.task_id,
                        state=self.state,
                        payload={"condition": task.skip_condition},
                        operation_result="SKIPPED",
                    )
                else:
                    updated = transition_task(task, TransitionEvent.MARK_READY)
                    self.graph = _replace_task(self.graph, updated)
                    self._emit_transition(
                        task,
                        updated,
                        operator="p1-orchestrator",
                    )
                changed = True

    def _settle_terminal(
        self,
        dispatched: list[str],
    ) -> ExecutionStepResult:
        statuses = {task.status for task in self.graph.tasks}
        if statuses <= {TaskStatus.COMPLETED, TaskStatus.SKIPPED}:
            self.state = RunControlState.COMPLETED
            self._terminal = ExecutionTerminal.COMPLETED
            if self.record_attempts and self.recorder is not None:
                self.recorder.finish_run(self.run_id, RunOutcome.COMPLETED)
        elif TaskStatus.REVIEW in statuses:
            self.state = RunControlState.WAITING_REVIEW
            self._terminal = ExecutionTerminal.WAITING_FOR_REVIEW
        elif TaskStatus.FAILED in statuses or TaskStatus.PAUSED in statuses:
            self.state = RunControlState.WAITING_HUMAN
            self._terminal = ExecutionTerminal.WAITING_FOR_HUMAN
        else:
            self.state = RunControlState.WAITING_HUMAN
            self._terminal = ExecutionTerminal.BLOCKED
        return self._terminal_result(dispatched)

    def _terminal_result(
        self,
        dispatched: list[str] | None = None,
    ) -> ExecutionStepResult:
        terminal = self._terminal or {
            RunControlState.PAUSED: ExecutionTerminal.PAUSED,
            RunControlState.WAITING_REVIEW: ExecutionTerminal.WAITING_FOR_REVIEW,
            RunControlState.WAITING_HUMAN: ExecutionTerminal.WAITING_FOR_HUMAN,
            RunControlState.COMPLETED: ExecutionTerminal.COMPLETED,
            RunControlState.FAILED: ExecutionTerminal.BLOCKED,
            RunControlState.RUNNING: ExecutionTerminal.RUNNING,
            RunControlState.IDLE: ExecutionTerminal.BLOCKED,
        }[self.state]
        reason = ""
        if terminal is ExecutionTerminal.WAITING_FOR_HUMAN:
            failed = [
                task.task_id
                for task in self.graph.tasks
                if task.status is TaskStatus.FAILED
            ]
            if failed:
                reason = f"FAILED:{','.join(failed)}"
            elif self._rework_counts:
                limited = max(self._rework_counts, key=self._rework_counts.get)
                reason = f"REWORK_LIMIT:{limited}"
        return ExecutionStepResult(
            terminal=terminal,
            dispatched_task_ids=tuple(dispatched or ()),
            state=self.state,
            reason=reason,
        )

    def _input_snapshot(self, task: TaskNode) -> dict[str, Any]:
        snapshot: dict[str, Any] = {
            "task_id": task.task_id,
            "graph_id": self.graph.graph_id,
            "graph_version": self.graph.version,
            "status": task.status.value,
        }
        if self.snapshot is not None:
            snapshot.update(
                {
                    "template_id": self.snapshot.template_id,
                    "template_version": self.snapshot.template_version,
                    "spec_id": self.snapshot.spec_id,
                    "spec_version": self.snapshot.spec_version,
                }
            )
        return snapshot

    def _task(self, task_id: str) -> TaskNode:
        task = self.graph.by_id.get(task_id)
        if task is None:
            raise OrchestratorError(
                "找不到任务",
                {"run_id": self.run_id, "task_id": task_id},
                code="TASK_NOT_FOUND",
                http_status=404,
            )
        return task

    def _emit_transition(
        self,
        before: TaskNode,
        after: TaskNode,
        *,
        operator: str,
    ) -> None:
        self._emit(
            EventType.TASK_TRANSITION,
            task_id=before.task_id,
            operator=operator,
            state=after.status,
            payload={
                "from": before.status.value,
                "to": after.status.value,
            },
            operation_result="SUCCESS",
        )

    def _emit(
        self,
        event_type: EventType,
        *,
        task_id: str | None = None,
        operator: str | None = None,
        state: RunControlState | TaskStatus | None = None,
        evidence_refs: tuple[str, ...] = (),
        payload: dict[str, Any] | None = None,
        operation_result: str | None = None,
    ) -> None:
        state_value = state.value if state is not None else None
        self.journal.emit(
            self.run_id,
            event_type,
            task_id=task_id,
            state=state_value,
            evidence_refs=evidence_refs,
            operator=operator,
            payload=payload,
            operation_result=operation_result,
        )

    def _result(
        self,
        operation: str,
        task_id: str | None = None,
        message: str = "",
    ) -> ControlActionResult:
        return ControlActionResult(
            run_id=self.run_id,
            task_id=task_id,
            operation=operation,
            accepted=True,
            state=self.state,
            message=message,
        )

    def _require_state(
        self,
        operation: str,
        allowed: set[RunControlState],
    ) -> None:
        if self.state not in allowed:
            self._raise_state(operation, allowed)

    def _raise_state(
        self,
        operation: str,
        allowed: set[RunControlState],
    ) -> None:
        raise OrchestratorError(
            "当前运行状态不允许该操作",
            {
                "run_id": self.run_id,
                "operation": operation,
                "state": self.state.value,
                "allowed": sorted(item.value for item in allowed),
            },
            code="RUN_CONTROL_STATE_INVALID",
            http_status=409,
        )


def _utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()
