"""P4 重试 / 转人工判定策略。

策略来源：orchestrator/agent-policy.md 第 4 节 L01/L02 判定规则（只读策略，不计数）。
- L01 自动重试需同时满足：临时性错误（E01/E04）+ 可安全重跑（rerunnable=True）
  + 额度未用尽（按任务计数，不跨任务累加）。
- 额度上限：E01 最多 2 次尝试（首次 + 1 次重试）；E04 同为最多 2 次尝试。
- 命中 E02/E03/E05/E07、未知错误、额度用尽 → L02 转人工，不自动修复。
- attempt_no 由 P1 的 RunRecorder 维护，本策略只读、不自增。
"""

from __future__ import annotations

from orchestrator.error_memory.error_memory import DecisionResult

# 冻结错误码 → 异常编号（error_memory_contract.md 第 3 节）
EXCEPTION_IDS: dict[str, str] = {
    "AGENT_TIMEOUT": "E01",
    "MISSING_DEPENDENCY": "E02",
    "CYCLIC_DEPENDENCY": "E03",
    "AGENT_OUTPUT_FORMAT_INVALID": "E04",
    "HIGH_RISK_SECURITY_ISSUE": "E05",
    "WORKFLOW_SCHEMA_INVALID": "E07",
}

# 允许重试的错误码 → 最大尝试次数（含首次）
RETRY_LIMITS: dict[str, int] = {
    "AGENT_TIMEOUT": 2,
    "AGENT_OUTPUT_FORMAT_INVALID": 2,
}

# 不在表内的错误码一律不允许重试：仅首次尝试
DEFAULT_RETRY_LIMIT = 1


def decide(code: str, attempt_no: int, rerunnable: bool) -> DecisionResult:
    """按 agent-policy 判定：重试（L01）还是转人工（L02）。"""
    exception_id = EXCEPTION_IDS.get(code)
    limit = RETRY_LIMITS.get(code, DEFAULT_RETRY_LIMIT)
    snapshot_ref = ""  # 快照引用由接口层/执行器持有，策略不保存现场

    if code not in RETRY_LIMITS:
        return DecisionResult(
            exception_id=exception_id,
            level="fatal",
            auto_action="block",
            hit_rule="L02",
            escalate=True,
            escalate_reason=f"错误码 {code} 不允许自动重试，转人工处理",
            snapshot_ref=snapshot_ref,
            details={"code": code, "attempt_no": attempt_no},
        )

    if not rerunnable:
        return DecisionResult(
            exception_id=exception_id,
            level="recoverable",
            auto_action="block",
            hit_rule="L02",
            escalate=True,
            escalate_reason="任务已产生不可回滚的写入，不能安全重跑，转人工确认",
            snapshot_ref=snapshot_ref,
            details={"code": code, "attempt_no": attempt_no, "rerunnable": rerunnable},
        )

    if attempt_no < limit:
        return DecisionResult(
            exception_id=exception_id,
            level="recoverable",
            auto_action="retry",
            hit_rule="L01",
            escalate=False,
            escalate_reason="",
            snapshot_ref=snapshot_ref,
            details={
                "code": code,
                "attempt_no": attempt_no,
                "retry_limit": limit,
                "rerunnable": rerunnable,
            },
        )

    return DecisionResult(
        exception_id=exception_id,
        level="recoverable",
        auto_action="block",
        hit_rule="L02",
        escalate=True,
        escalate_reason=f"错误码 {code} 重试额度已用尽（{limit} 次尝试），转人工处理",
        snapshot_ref=snapshot_ref,
        details={
            "code": code,
            "attempt_no": attempt_no,
            "retry_limit": limit,
            "rerunnable": rerunnable,
        },
    )
