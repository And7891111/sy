"""Structured P1 orchestration errors."""

from __future__ import annotations

from typing import Any


class OrchestratorError(Exception):
    code = "ORCHESTRATOR_ERROR"
    http_status = 500

    def __init__(
        self,
        message: str,
        details: dict[str, Any] | None = None,
        *,
        code: str | None = None,
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if code is not None:
            self.code = code
        if http_status is not None:
            self.http_status = http_status

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": dict(self.details),
        }


class TaskGraphInvalidError(OrchestratorError):
    code = "TASK_GRAPH_INVALID"
    http_status = 422


class InvalidTransitionError(OrchestratorError):
    code = "INVALID_TASK_TRANSITION"
    http_status = 409


class LoopContractError(OrchestratorError):
    code = "LOOP_CONTRACT_VIOLATION"
    http_status = 500
