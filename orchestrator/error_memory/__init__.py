"""
error_memory 包：异常处理 + 会话记忆机制
包级导出：
    from orchestrator.error_memory import global_session_memory, ErrorMemoryHandler
"""
from .error_memory import (
    ExecutionSnapshot,
    SessionMemory,
    WrappedError,
    ErrorMemoryHandler,
    global_session_memory,
    AttemptRecord,
    DecisionResult,
)
from .exceptions import (
    WorkflowEngineBaseError,
    AgentTimeoutError,          # E01
    MissingDependencyError,     # E02
    CyclicDependencyError,      # E03
    AgentOutputFormatError,     # E04
    HighRiskSecurityError,      # E05
    WorkflowSchemaInvalidError, # E07 Schema非法
    WorkflowReferenceError,     # E07 引用非法
    EmptySpecError,
    NoUsableFeatureError,
    PayloadTooLargeError,
)
__all__ = [
    # 核心实现
    "ExecutionSnapshot",
    "SessionMemory",
    "WrappedError",
    "ErrorMemoryHandler",
    "global_session_memory",
    "AttemptRecord",
    "DecisionResult",
    # 业务异常
    "WorkflowEngineBaseError",
    "AgentTimeoutError",
    "MissingDependencyError",
    "CyclicDependencyError",
    "AgentOutputFormatError",
    "HighRiskSecurityError",
    "WorkflowSchemaInvalidError",
    "WorkflowReferenceError",
    "EmptySpecError",
    "NoUsableFeatureError",
    "PayloadTooLargeError",
]
__version__ = "1.0.0"
