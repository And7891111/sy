"""P4 沙箱执行器。

职责（docs/skeleton.md 第 4 节）：节点执行、重试、转人工。

流程约定：
- 任务状态一律走 P1 状态机（orchestrator/core/state_machine.py），不自行发明状态；
  正常路径 READY → RUNNING → REVIEW（交给 P3）；失败路径 RUNNING → FAILED
  （可重试时 FAILED → RETRY → READY → RUNNING 循环；不可重试时停在 FAILED 等人工）。
- 每次尝试经 P1 RunRecorder 记录（start_node / finish_node），attempt_no 由其维护。
- 失败判定交给 policy.decide（agent-policy L01/L02），执行器只执行结论。
- 每次尝试结束向异常记忆快照追加 AttemptRecord（契约规定由运行时 P4 写，
  只追加不改写，首次失败记录不可覆盖）。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Protocol

from orchestrator.core.run_records import NodeOutcome, RunRecorder
from orchestrator.core.state_machine import TransitionEvent, transition_task
from orchestrator.core.task_graph import TaskNode, TaskStatus
from orchestrator.error_memory.error_memory import (
    AttemptRecord,
    DecisionResult,
    ExecutionSnapshot,
)
from orchestrator.sandbox.exceptions import SandboxError
from orchestrator.sandbox.policy import decide as default_decide


class TaskHandler(Protocol):
    """任务处理器协议：执行器只管流程，"怎么生成内容"由 handler 决定。

    实现方约定：
    - 成功：返回 result dict（至少含产物定位信息）。
    - 业务失败：抛 orchestrator/sandbox/exceptions.py 中定义的 SandboxError 子类。
    - 禁止抛裸 Exception 表达业务失败（会被降级为 INTERNAL_ERROR 转人工）。
    """

    def execute(self, task: TaskNode, attempt_no: int) -> dict[str, Any]: ...


@dataclass
class TaskExecutionResult:
    """单任务的最终执行结果，供编排层/演示层消费。"""

    task_id: str
    status: str                 # 最终任务状态（REVIEW / FAILED 等）
    outcome: str                # success / failed
    attempts: int               # 实际尝试次数
    escalated: bool             # 是否转人工（L02）
    decision: DecisionResult | None
    result: dict[str, Any] | None
    error: dict[str, Any] | None


class SandboxExecutor:
    """驱动单任务从 READY 到 REVIEW/FAILED 的完整尝试循环。"""

    def __init__(
        self,
        recorder: RunRecorder,
        handler: TaskHandler,
        snapshot: ExecutionSnapshot | None = None,
        policy=default_decide,
        retry_backoff_s: float = 2.0,
    ) -> None:
        self.recorder = recorder
        self.handler = handler
        self.snapshot = snapshot
        self.policy = policy
        # agent-policy 第 6 节：backoff_hint 缺省 2s；0 可禁用（测试用）
        self.retry_backoff_s = retry_backoff_s

    def run_task(
        self,
        run_id: str,
        task: TaskNode,
        input_snapshot: dict[str, Any] | None = None,
    ) -> TaskExecutionResult:
        """执行一个任务，直到成功进入 REVIEW 或失败转人工停在 FAILED。"""
        if task.status is not TaskStatus.READY:
            raise SandboxError(
                f"任务 {task.task_id} 状态为 {task.status.value}，只能从 READY 开始执行",
                {"task_id": task.task_id, "status": task.status.value},
            )

        current = transition_task(task, TransitionEvent.START)  # READY → RUNNING
        attempts = 0

        while True:
            attempts += 1
            node = self.recorder.start_node(
                run_id,
                task.task_id,
                input_snapshot or {"title": task.title, "role": task.role},
            )
            # 尝试编号以 P1 RunRecorder 为准：同一任务跨多次 run_task 调用
            # （例如 P3 退回后重新执行）必须继续递增，不能从 1 重来。
            attempt_no = node.attempt_no
            started = time.monotonic()

            try:
                result = self.handler.execute(current, attempt_no)
            except SandboxError as exc:
                duration_ms = int((time.monotonic() - started) * 1000)
                error_payload = {
                    "code": exc.code,
                    "message": exc.message,
                    "details": {
                        **exc.details,
                        "task_id": task.task_id,
                        "attempt_no": attempt_no,
                    },
                }
                self.recorder.finish_node(
                    run_id,
                    task.task_id,
                    node.attempt_no,
                    NodeOutcome.FAILED,
                    error=error_payload,
                )
                self._append_failure_attempt(task.task_id, attempt_no, exc, duration_ms)
                decision = self.policy(exc.code, attempt_no, exc.rerunnable)

                if decision.auto_action == "retry":
                    if self.retry_backoff_s > 0:
                        time.sleep(self.retry_backoff_s)
                    current = transition_task(current, TransitionEvent.FAIL)    # → FAILED
                    current = transition_task(current, TransitionEvent.RETRY)   # → READY
                    current = transition_task(current, TransitionEvent.START)   # → RUNNING
                    continue

                # L02：停在 FAILED，等待人工接管（修复后重跑或退回改规格）
                current = transition_task(current, TransitionEvent.FAIL)
                return TaskExecutionResult(
                    task_id=task.task_id,
                    status=current.status.value,
                    outcome="failed",
                    attempts=attempts,
                    escalated=decision.escalate,
                    decision=decision,
                    result=None,
                    error=error_payload,
                )
            except Exception as exc:  # 未预期异常：降级 INTERNAL_ERROR，不重试
                duration_ms = int((time.monotonic() - started) * 1000)
                error_payload = {
                    "code": "INTERNAL_ERROR",
                    "message": "任务执行出现未预期错误，请稍后重试或联系负责人",
                    "details": {"task_id": task.task_id, "attempt_no": attempt_no},
                }
                self.recorder.finish_node(
                    run_id,
                    task.task_id,
                    node.attempt_no,
                    NodeOutcome.FAILED,
                    error=error_payload,
                )
                self._append_unexpected_attempt(task.task_id, attempt_no, duration_ms)
                decision = self.policy("INTERNAL_ERROR", attempt_no, False)
                current = transition_task(current, TransitionEvent.FAIL)
                # 堆栈只进服务端日志，不进对外 error（agent-policy 通用禁令 3）
                self._log_unexpected(task.task_id, attempt_no, exc)
                return TaskExecutionResult(
                    task_id=task.task_id,
                    status=current.status.value,
                    outcome="failed",
                    attempts=attempts,
                    escalated=decision.escalate,
                    decision=decision,
                    result=None,
                    error=error_payload,
                )

            duration_ms = int((time.monotonic() - started) * 1000)
            result_payload = dict(result)
            self.recorder.finish_node(
                run_id,
                task.task_id,
                node.attempt_no,
                NodeOutcome.SUCCEEDED,
                result=result_payload,
            )
            self._append_success_attempt(task.task_id, attempt_no, duration_ms)
            current = transition_task(current, TransitionEvent.SUBMIT_REVIEW)  # → REVIEW
            return TaskExecutionResult(
                task_id=task.task_id,
                status=current.status.value,
                outcome="success",
                attempts=attempts,
                escalated=False,
                decision=None,
                result=result_payload,
                error=None,
            )

    # ---- AttemptRecord 追加（契约：只追加不改写）----

    def _append_success_attempt(
        self, task_id: str, attempt_no: int, duration_ms: int
    ) -> None:
        self._append(
            AttemptRecord(
                attempt_no=attempt_no,
                task_id=task_id,
                exception_id=None,
                exception_code=None,
                outcome="success",
                has_side_effect=True,
                rerunnable=False,
                log_ref=None,
                duration_ms=duration_ms,
            )
        )

    def _append_failure_attempt(
        self, task_id: str, attempt_no: int, exc: SandboxError, duration_ms: int
    ) -> None:
        self._append(
            AttemptRecord(
                attempt_no=attempt_no,
                task_id=task_id,
                exception_id=exc.exception_id or None,
                exception_code=exc.code,
                outcome=exc.outcome,
                has_side_effect=exc.has_side_effect,
                rerunnable=exc.rerunnable,
                # 首次失败日志须永久保留引用（契约 2.2）
                log_ref=f"{task_id}.att{attempt_no}.log",
                duration_ms=duration_ms,
            )
        )

    def _append_unexpected_attempt(
        self, task_id: str, attempt_no: int, duration_ms: int
    ) -> None:
        self._append(
            AttemptRecord(
                attempt_no=attempt_no,
                task_id=task_id,
                exception_id=None,
                exception_code="INTERNAL_ERROR",
                outcome="failed",
                has_side_effect=False,
                rerunnable=False,
                log_ref=f"{task_id}.att{attempt_no}.log",
                duration_ms=duration_ms,
            )
        )

    def _append(self, record: AttemptRecord) -> None:
        if self.snapshot is not None:
            self.snapshot.attempts.append(record)

    @staticmethod
    def _log_unexpected(task_id: str, attempt_no: int, exc: Exception) -> None:
        import logging

        logging.getLogger(__name__).exception(
            "任务 %s 第 %d 次尝试出现未预期异常：%r",
            task_id,
            attempt_no,
            exc,
        )
