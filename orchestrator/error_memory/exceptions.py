"""
自定义业务异常，异常记忆模块捕获这些异常做标准化输出
对应 list_rules.md E01‑E07
"""

class WorkflowEngineBaseError(Exception):
    """引擎所有业务异常基类"""
    code: str
    http_status: int

    def __init__(self, message: str, details: dict = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


# E01 网络超时
class AgentTimeoutError(WorkflowEngineBaseError):
    code = "AGENT_TIMEOUT"
    http_status = 422

# E02 依赖缺失
class MissingDependencyError(WorkflowEngineBaseError):
    code = "MISSING_DEPENDENCY"
    http_status = 422

# E03 循环依赖
class CyclicDependencyError(WorkflowEngineBaseError):
    code = "CYCLIC_DEPENDENCY"
    http_status = 409
    def __init__(self, message: str, cycle_task_ids: list, details: dict = None):
        # 拷贝调用方传入的 details，避免向上写入时污染调用方字典
        super().__init__(message, dict(details or {}))
        self.cycle_task_ids = cycle_task_ids
        self.details["cycle_task_ids"] = cycle_task_ids

# E04 Agent输出JSON格式错误
class AgentOutputFormatError(WorkflowEngineBaseError):
    code = "AGENT_OUTPUT_FORMAT_INVALID"
    http_status = 422

# E05 高危安全漏洞阻断
class HighRiskSecurityError(WorkflowEngineBaseError):
    code = "HIGH_RISK_SECURITY_ISSUE"
    http_status = 422

# E06 普通告警：不抛异常，走warnings列表，不需要Exception

# E07 Workflow配置错误
class WorkflowSchemaInvalidError(WorkflowEngineBaseError):
    code = "WORKFLOW_SCHEMA_INVALID"
    http_status = 400

class WorkflowReferenceError(WorkflowEngineBaseError):
    code = "WORKFLOW_REF_ERROR"
    http_status = 422

# 输入规格相关
class EmptySpecError(WorkflowEngineBaseError):
    code = "EMPTY_SPEC"
    http_status = 400

class NoUsableFeatureError(WorkflowEngineBaseError):
    code = "NO_USABLE_FEATURE"
    http_status = 422

# 请求体积超限
class PayloadTooLargeError(WorkflowEngineBaseError):
    code = "PAYLOAD_TOO_LARGE"
    http_status = 413
