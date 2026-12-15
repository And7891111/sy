"""P4 沙箱业务异常定义。

契约来源：docs/error_memory_contract.md 第 3 节错误码清单（冻结，字段只增不改）。
沙箱内的任务处理器只允许抛出这些业务异常，执行器据其判定重试或转人工。
禁止在处理器里抛裸 Exception 表达业务失败——未预期异常会被执行器统一
降级为 INTERNAL_ERROR 并转人工（不重试、不泄露堆栈）。
"""

from __future__ import annotations


class SandboxError(Exception):
    """沙箱业务异常基类。

    子类必须绑定：code（冻结错误码）、exception_id（E01~E07）、
    outcome（写入 AttemptRecord.outcome 的取值）。
    rerunnable：该任务是否可安全重跑（幂等或可回滚）；
    has_side_effect：本次尝试是否已产生写入/提交等副作用。
    """

    code = "INTERNAL_ERROR"
    exception_id = ""  # E01~E07；未登记编号留空
    outcome = "failed"
    default_rerunnable = False
    default_has_side_effect = False

    def __init__(
        self,
        message: str,
        details: dict | None = None,
        *,
        rerunnable: bool | None = None,
        has_side_effect: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = dict(details or {})
        self.rerunnable = (
            self.default_rerunnable if rerunnable is None else rerunnable
        )
        self.has_side_effect = (
            self.default_has_side_effect
            if has_side_effect is None
            else has_side_effect
        )


class SandboxTimeoutError(SandboxError):
    """E01：Agent 调用超时 / 网络临时抖动。没拿到产物才算超时。"""

    code = "AGENT_TIMEOUT"
    exception_id = "E01"
    outcome = "timeout"
    default_rerunnable = True


class SandboxOutputFormatError(SandboxError):
    """E04：拿到了产物但格式非法（解析失败/缺必填字段）。与 E01 不得混判。"""

    code = "AGENT_OUTPUT_FORMAT_INVALID"
    exception_id = "E04"
    outcome = "invalid_output"
    default_rerunnable = True


class SandboxSecurityError(SandboxError):
    """E05：高危安全漏洞。阻断、不降级、不重试，强制转人工。"""

    code = "HIGH_RISK_SECURITY_ISSUE"
    exception_id = "E05"
    outcome = "failed"


class SandboxMissingDependencyError(SandboxError):
    """E02：前置依赖缺失。直接转人工，不重试。"""

    code = "MISSING_DEPENDENCY"
    exception_id = "E02"
    outcome = "failed"
