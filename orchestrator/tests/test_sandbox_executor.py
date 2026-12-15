"""P4 沙箱执行器测试：成功路径、重试、额度用尽转人工、致命错误不重试。"""

from __future__ import annotations

from orchestrator.core.events import EventJournal
from orchestrator.core.run_records import RunRecorder
from orchestrator.core.task_graph import TaskNode, TaskStatus
from orchestrator.error_memory.error_memory import ExecutionSnapshot
from orchestrator.sandbox.exceptions import (
    SandboxOutputFormatError,
    SandboxSecurityError,
    SandboxTimeoutError,
)
from orchestrator.sandbox.executor import SandboxExecutor
from orchestrator.sandbox.handlers import LocalTemplateHandler


def make_task(task_id: str = "T-99") -> TaskNode:
    return TaskNode(
        task_id=task_id,
        title="P4 sandbox test task",
        role="backend",
        status=TaskStatus.READY,
    )


def make_executor(handler, snapshot=None) -> SandboxExecutor:
    recorder = RunRecorder(EventJournal())
    recorder.start_run("R-TEST", "G-TEST", "1.0")
    if snapshot is None:
        snapshot = ExecutionSnapshot(
            snapshot_id="snap-test", spec_raw="test", workflow_input=None
        )
    return SandboxExecutor(
        recorder=recorder, handler=handler, snapshot=snapshot, retry_backoff_s=0
    )


class FlakyHandler:
    """前 fail_times 次抛指定异常，之后返回成功结果。"""

    def __init__(self, exc, fail_times: int) -> None:
        self.exc = exc
        self.fail_times = fail_times
        self.calls = 0

    def execute(self, task, attempt_no):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise self.exc(f"{task.task_id} 第 {self.calls} 次失败")
        return {"task_id": task.task_id, "artifact": "ok.md"}


def test_success_path(tmp_path):
    task = make_task()
    snapshot = ExecutionSnapshot(
        snapshot_id="s", spec_raw="t", workflow_input=None
    )
    executor = make_executor(LocalTemplateHandler(base_dir=tmp_path), snapshot)

    outcome = executor.run_task("R-TEST", task)

    assert outcome.outcome == "success"
    assert outcome.status == "REVIEW"
    assert outcome.attempts == 1
    assert outcome.escalated is False
    assert snapshot.attempts[0].outcome == "success"
    artifact = tmp_path / "tasks" / "T-99" / "artifact.md"
    assert artifact.exists()


def test_timeout_retry_then_success():
    snapshot = ExecutionSnapshot(
        snapshot_id="s", spec_raw="t", workflow_input=None
    )
    handler = FlakyHandler(SandboxTimeoutError, fail_times=1)
    executor = make_executor(handler, snapshot)

    outcome = executor.run_task("R-TEST", make_task())

    assert outcome.outcome == "success"
    assert outcome.status == "REVIEW"
    assert outcome.attempts == 2
    assert [a.outcome for a in snapshot.attempts] == ["timeout", "success"]
    # E01 重试额度为 2 次尝试，未用尽时判定为 L01 重试
    assert handler.calls == 2


def test_timeout_exhausted_escalates():
    snapshot = ExecutionSnapshot(
        snapshot_id="s", spec_raw="t", workflow_input=None
    )
    handler = FlakyHandler(SandboxTimeoutError, fail_times=99)
    executor = make_executor(handler, snapshot)

    outcome = executor.run_task("R-TEST", make_task())

    assert outcome.outcome == "failed"
    assert outcome.status == "FAILED"
    assert outcome.escalated is True
    assert outcome.attempts == 2
    assert outcome.decision.hit_rule == "L02"
    assert outcome.error["code"] == "AGENT_TIMEOUT"


def test_invalid_output_retry_then_success():
    snapshot = ExecutionSnapshot(
        snapshot_id="s", spec_raw="t", workflow_input=None
    )
    handler = FlakyHandler(SandboxOutputFormatError, fail_times=1)
    executor = make_executor(handler, snapshot)

    outcome = executor.run_task("R-TEST", make_task())

    assert outcome.status == "REVIEW"
    assert outcome.attempts == 2
    assert [a.outcome for a in snapshot.attempts] == ["invalid_output", "success"]


def test_security_issue_no_retry():
    snapshot = ExecutionSnapshot(
        snapshot_id="s", spec_raw="t", workflow_input=None
    )
    handler = FlakyHandler(SandboxSecurityError, fail_times=99)
    executor = make_executor(handler, snapshot)

    outcome = executor.run_task("R-TEST", make_task())

    # E05 高危安全问题：不重试、不降级，直接转人工
    assert outcome.attempts == 1
    assert outcome.escalated is True
    assert outcome.status == "FAILED"
    assert outcome.error["code"] == "HIGH_RISK_SECURITY_ISSUE"


def test_unexpected_exception_escalates_as_internal_error():
    snapshot = ExecutionSnapshot(
        snapshot_id="s", spec_raw="t", workflow_input=None
    )
    handler = FlakyHandler(RuntimeError, fail_times=99)
    executor = make_executor(handler, snapshot)

    outcome = executor.run_task("R-TEST", make_task())

    # 未预期异常：降级为 INTERNAL_ERROR，不重试、不泄露堆栈
    assert outcome.attempts == 1
    assert outcome.escalated is True
    assert outcome.status == "FAILED"
    assert outcome.error["code"] == "INTERNAL_ERROR"
    assert "RuntimeError" not in outcome.error["message"]


def test_task_not_ready_rejected():
    task = TaskNode(
        task_id="T-00",
        title="not ready",
        role="dev",
        status=TaskStatus.PLANNED,
    )
    executor = make_executor(LocalTemplateHandler(base_dir="artifacts"))

    try:
        executor.run_task("R-TEST", task)
        raised = False
    except Exception:
        raised = True

    assert raised is True
