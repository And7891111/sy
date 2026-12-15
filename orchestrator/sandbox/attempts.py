"""P4 尝试台账：每次调用与重试独立编号，可分别查明首次执行与重试记录。

作业3 要求（P4 第 4 条）：每次调用和重试分配独立尝试编号，
记录耗时、输入输出引用与错误；向 P1 返回执行状态，向 P3 提供产物和证据。

口径说明：
- 尝试编号对 ``(run_id, task_id)`` 唯一、从 1 开始单调递增，重试必须新编号，
  不复用也不覆盖上一次记录；
- 一次尝试下可挂多条模型调用（``AICallLog``），调用编号形如 ``AI-developer-0003``；
- 记录只存"引用"（路径 / 摘要指纹），不存模型全文与密钥；
- 台账同时落盘 ``attempts.json``（可整体比对）与 ``attempts.jsonl``（只追加，
  用于回放与审计），进程结束后仍能按运行查回。
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from orchestrator.sandbox.ai_client import AICallRecord
from orchestrator.sandbox.exceptions import SandboxError
from orchestrator.sandbox.workspace import RUNS_ROOT

SCHEMA = "p4.attempts/1.0"

RUNNING = "RUNNING"
SUCCEEDED = "SUCCEEDED"
FAILED = "FAILED"

VERIFIED = "VERIFIED"
VERIFICATION_FAILED = "VERIFICATION_FAILED"
NOT_VERIFIED = "NOT_VERIFIED"


class AttemptLedgerError(SandboxError):
    """尝试台账冲突（重复编号、未知尝试）。"""

    code = "ATTEMPT_LEDGER_CONFLICT"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ExecutionAttempt:
    """一次任务尝试的完整运行记录。"""

    run_id: str
    task_id: str
    attempt_no: int
    status: str
    started_at: str
    finished_at: str | None = None
    duration_ms: int = 0
    phase: str = "EXECUTION"
    input_refs: tuple[str, ...] = ()
    output_refs: tuple[str, ...] = ()
    log_refs: tuple[str, ...] = ()
    report_ref: str | None = None
    verification_status: str = NOT_VERIFIED
    error: dict[str, Any] | None = None
    ai_calls: tuple[dict[str, Any], ...] = ()
    retry_of: int | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "task_id": self.task_id,
            "attempt_no": self.attempt_no,
            "status": self.status,
            "phase": self.phase,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "input_refs": list(self.input_refs),
            "output_refs": list(self.output_refs),
            "log_refs": list(self.log_refs),
            "report_ref": self.report_ref,
            "verification_status": self.verification_status,
            "error": dict(self.error) if self.error else None,
            "ai_calls": [dict(item) for item in self.ai_calls],
            "retry_of": self.retry_of,
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "ExecutionAttempt":
        return cls(
            run_id=str(payload["run_id"]),
            task_id=str(payload["task_id"]),
            attempt_no=int(payload["attempt_no"]),
            status=str(payload["status"]),
            started_at=str(payload["started_at"]),
            finished_at=payload.get("finished_at"),
            duration_ms=int(payload.get("duration_ms") or 0),
            phase=str(payload.get("phase") or "EXECUTION"),
            input_refs=tuple(payload.get("input_refs") or ()),
            output_refs=tuple(payload.get("output_refs") or ()),
            log_refs=tuple(payload.get("log_refs") or ()),
            report_ref=payload.get("report_ref"),
            verification_status=str(payload.get("verification_status") or NOT_VERIFIED),
            error=payload.get("error"),
            ai_calls=tuple(payload.get("ai_calls") or ()),
            retry_of=payload.get("retry_of"),
        )


class AttemptLedger:
    """一次运行的尝试台账（内存 + 落盘）。"""

    def __init__(self, run_id: str, root: str | Path = RUNS_ROOT) -> None:
        self.run_id = run_id
        self.run_dir = Path(root).resolve() / run_id
        self._lock = threading.Lock()
        self._attempts: dict[tuple[str, int], ExecutionAttempt] = {}

    # ---- 写入 ----

    def start(
        self,
        task_id: str,
        *,
        attempt_no: int | None = None,
        input_refs: Iterable[str] = (),
        phase: str = "EXECUTION",
    ) -> ExecutionAttempt:
        """开启一次尝试。编号由 P1 运行记录给出时必须单调递增且不重复。"""
        with self._lock:
            existing = [no for (tid, no) in self._attempts if tid == task_id]
            next_no = max(existing, default=0) + 1
            if attempt_no is None:
                attempt_no = next_no
            elif attempt_no != next_no:
                raise AttemptLedgerError(
                    "尝试编号必须连续递增，不能复用或跳号",
                    {"task_id": task_id, "expected": next_no, "given": attempt_no},
                )
            attempt = ExecutionAttempt(
                run_id=self.run_id,
                task_id=task_id,
                attempt_no=attempt_no,
                status=RUNNING,
                started_at=_now(),
                phase=phase,
                input_refs=tuple(input_refs),
                retry_of=attempt_no - 1 if attempt_no > 1 else None,
            )
            self._attempts[(task_id, attempt_no)] = attempt
        return attempt

    def add_ai_call(self, attempt: ExecutionAttempt, record: AICallRecord) -> ExecutionAttempt:
        return self._update(
            attempt,
            ai_calls=(*attempt.ai_calls, record.as_dict()),
        )

    def add_ai_calls(
        self, attempt: ExecutionAttempt, records: Iterable[AICallRecord]
    ) -> ExecutionAttempt:
        return self._update(
            attempt,
            ai_calls=(*attempt.ai_calls, *(item.as_dict() for item in records)),
        )

    def finish(
        self,
        attempt: ExecutionAttempt,
        *,
        status: str,
        output_refs: Iterable[str] = (),
        log_refs: Iterable[str] = (),
        report_ref: str | None = None,
        verification_status: str = NOT_VERIFIED,
        error: Mapping[str, Any] | None = None,
        duration_ms: int | None = None,
    ) -> ExecutionAttempt:
        finished = _now()
        elapsed = duration_ms
        if elapsed is None:
            elapsed = int(
                (
                    datetime.fromisoformat(finished)
                    - datetime.fromisoformat(attempt.started_at)
                ).total_seconds()
                * 1000
            )
        updated = self._update(
            attempt,
            status=status,
            finished_at=finished,
            duration_ms=max(elapsed, 0),
            output_refs=tuple(output_refs),
            log_refs=tuple(log_refs),
            report_ref=report_ref,
            verification_status=verification_status,
            error=dict(error) if error else None,
        )
        self.persist()
        return updated

    def _update(self, attempt: ExecutionAttempt, **changes: Any) -> ExecutionAttempt:
        with self._lock:
            updated = replace(attempt, **changes)
            self._attempts[(attempt.task_id, attempt.attempt_no)] = updated
        return updated

    # ---- 查询 ----

    def get(self, task_id: str, attempt_no: int) -> ExecutionAttempt | None:
        return self._attempts.get((task_id, attempt_no))

    def list_for_task(self, task_id: str) -> tuple[ExecutionAttempt, ...]:
        return tuple(
            sorted(
                (item for (tid, _), item in self._attempts.items() if tid == task_id),
                key=lambda item: item.attempt_no,
            )
        )

    def first(self, task_id: str) -> ExecutionAttempt | None:
        """首次执行记录（作业3 验收：首次执行与重试可分别查到）。"""
        items = self.list_for_task(task_id)
        return items[0] if items else None

    def retries(self, task_id: str) -> tuple[ExecutionAttempt, ...]:
        """重试记录（不含首次执行）。"""
        return self.list_for_task(task_id)[1:]

    def all(self) -> tuple[ExecutionAttempt, ...]:
        return tuple(
            sorted(
                self._attempts.values(),
                key=lambda item: (item.task_id, item.attempt_no),
            )
        )

    def summary(self) -> dict[str, Any]:
        tasks: dict[str, Any] = {}
        for attempt in self.all():
            entry = tasks.setdefault(
                attempt.task_id,
                {"attempts": 0, "first_status": None, "final_status": None, "retried": False},
            )
            entry["attempts"] += 1
            if entry["first_status"] is None:
                entry["first_status"] = attempt.verification_status
            entry["final_status"] = attempt.verification_status
        for task_id, entry in tasks.items():
            entry["retried"] = len(self.list_for_task(task_id)) > 1
        return {
            "schema": SCHEMA,
            "run_id": self.run_id,
            "attempts": len(self._attempts),
            "tasks": tasks,
            "ai_calls": sum(len(item.ai_calls) for item in self.all()),
        }

    # ---- 落盘 ----

    def persist(self) -> str:
        self.run_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema": SCHEMA,
            "run_id": self.run_id,
            "written_at": _now(),
            "summary": self.summary(),
            "attempts": [item.as_dict() for item in self.all()],
        }
        target = self.run_dir / "attempts.json"
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with (self.run_dir / "attempts.jsonl").open("a", encoding="utf-8") as handle:
            for attempt in self.all():
                if attempt.finished_at:
                    handle.write(json.dumps(attempt.as_dict(), ensure_ascii=False) + "\n")
        return str(target)

    @classmethod
    def load(cls, run_id: str, root: str | Path = RUNS_ROOT) -> "AttemptLedger":
        """从磁盘读回一次运行的台账（重启后仍可查首次与重试）。"""
        ledger = cls(run_id, root)
        path = ledger.run_dir / "attempts.json"
        if not path.is_file():
            return ledger
        payload = json.loads(path.read_text(encoding="utf-8"))
        for item in payload.get("attempts") or []:
            attempt = ExecutionAttempt.from_dict(item)
            ledger._attempts[(attempt.task_id, attempt.attempt_no)] = attempt
        return ledger


def load_attempts(run_id: str, root: str | Path = RUNS_ROOT) -> tuple[ExecutionAttempt, ...]:
    """便捷函数：按运行编号读回全部尝试记录。"""
    return AttemptLedger.load(run_id, root).all()
