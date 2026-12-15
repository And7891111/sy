"""P2 分解服务的结构化错误定义。

错误体结构与 P1 契约（orchestrator/contracts/error-codes.md）一致：
    {"code": "...", "message": "...", "details": {...}}
"""

from __future__ import annotations

from typing import Any

from orchestrator.core.errors import OrchestratorError


class DecomposerError(OrchestratorError):
    """P2 分解服务错误基类。"""

    code = "DECOMPOSER_ERROR"
    http_status = 500


class SpecInvalidError(DecomposerError):
    """规格输入不合法（EMPTY_SPEC 400 / PAYLOAD_TOO_LARGE 413 等）。"""

    code = "EMPTY_SPEC"
    http_status = 400


class PlanInvalidError(DecomposerError):
    """模型/模板产出的分解计划结构不合法。"""

    code = "PLAN_INVALID"
    http_status = 422


class GraphRejectedError(DecomposerError):
    """分解结果未通过三项校验，整份计划退回（编号重复/前置缺失/依赖成环）。"""

    code = "TASK_GRAPH_INVALID"
    http_status = 422


class ProviderError(DecomposerError):
    """模型网关调用失败（真实模式下请求异常、响应无法解析等）。"""

    code = "PROVIDER_ERROR"
    http_status = 502


def error_to_dict(exc: DecomposerError) -> dict[str, Any]:
    return exc.to_dict()
