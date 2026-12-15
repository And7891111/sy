"""P4 沙箱执行模块。

职责（docs/skeleton.md 第 4 节）：节点执行、重试、转人工；作业3 再补齐
共用 AI 调用、开发 Agent、隔离工作区、验证执行器与尝试台账。

- ``ai_client``：五角色 + PM 节点共用的模型调用模块（统一参数/超时/错误/返回）
- ``dev_agent``：开发 Agent（讨论态评估、执行态产出代码或补丁）
- ``workspace``：按 run/task/attempt 隔离的工作区与检查点
- ``verifier``：验证执行器（日志、退出结果、机器可读测试报告）
- ``attempts``：尝试台账（每次调用与重试独立编号，可查首次与重试）
- ``dev_handler``：把上述模块串成 P4 的 TaskHandler
- ``executor``：驱动单任务尝试循环，对接 P1 状态机与运行记录
- ``handlers`` / ``llm_handler``：既有的本地模板与单次 LLM 产物处理器
- ``policy``：重试/转人工判定（agent-policy L01/L02 规则）
- ``exceptions``：绑定冻结错误码的沙箱业务异常
"""

from orchestrator.sandbox.ai_client import (
    AIClient,
    AIConfig,
    AICallRecord,
    AIResponse,
    SHARED_ROLES,
    role_profile,
    shared_client,
)
from orchestrator.sandbox.attempts import (
    AttemptLedger,
    ExecutionAttempt,
    load_attempts,
)
from orchestrator.sandbox.dev_agent import (
    DevAgent,
    FileChange,
    Implementation,
    ImplementationAssessment,
)
from orchestrator.sandbox.dev_handler import (
    DevAgentHandler,
    build_artifact_evidence,
)
from orchestrator.sandbox.executor import SandboxExecutor, TaskExecutionResult
from orchestrator.sandbox.handlers import LocalTemplateHandler
from orchestrator.sandbox.llm_handler import (
    LLMHandler,
    OpenAICompatGateway,
    mock_artifact,
    scan_security,
)
from orchestrator.sandbox.verifier import (
    CheckResult,
    TestCaseResult,
    VerificationReport,
    Verifier,
)
from orchestrator.sandbox.workspace import (
    CheckpointRecord,
    RunWorkspace,
    WorkspaceError,
)

__all__ = [
    "AIClient",
    "AIConfig",
    "AICallRecord",
    "AIResponse",
    "SHARED_ROLES",
    "role_profile",
    "shared_client",
    "AttemptLedger",
    "ExecutionAttempt",
    "load_attempts",
    "DevAgent",
    "DevAgentHandler",
    "build_artifact_evidence",
    "FileChange",
    "Implementation",
    "ImplementationAssessment",
    "SandboxExecutor",
    "TaskExecutionResult",
    "LocalTemplateHandler",
    "LLMHandler",
    "OpenAICompatGateway",
    "mock_artifact",
    "scan_security",
    "Verifier",
    "VerificationReport",
    "CheckResult",
    "TestCaseResult",
    "RunWorkspace",
    "CheckpointRecord",
    "WorkspaceError",
]
