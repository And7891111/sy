"""
模块：异常处理 + 会话记忆机制
职责：
1. ExecutionSnapshot：保存单次运行临时快照（原始输入、解析半成品、部分任务、告警、尝试记录）
2. SessionMemory：内存保存最近一次执行快照，进程销毁全部丢失，不写文件/db
3. ErrorMemoryHandler：把业务异常包装成API契约标准error结构
约束：不自动持久化规则，长期规则依靠外部Workflow JSON配置
契约来源：docs/error_memory_contract.md v1.0
"""
from dataclasses import dataclass, field
import logging
import time
from typing import Optional, Dict, Any, List
from .exceptions import WorkflowEngineBaseError

# 只取 logger，不注册处理器；堆栈输出方式由接入方通过 logging 配置决定
logger = logging.getLogger(__name__)


@dataclass
class AttemptRecord:
    """尝试记录，由运行时P4追加写入快照，契约来源 error_memory_contract.md 2.2"""
    attempt_no: int
    task_id: str
    exception_id: Optional[str]   # E01~E07，无异常为None
    exception_code: Optional[str]
    outcome: str  # success / timeout / invalid_output / failed
    has_side_effect: bool
    rerunnable: bool
    log_ref: Optional[str]
    duration_ms: int


@dataclass
class DecisionResult:
    """监控判定结果，输出给编排器消费，契约来源 error_memory_contract.md 2.5"""
    exception_id: Optional[str]
    level: str          # fatal / recoverable / warning
    auto_action: str    # retry / block / warning_only / none
    hit_rule: str       # L01 / L02 / "-"
    escalate: bool
    escalate_reason: str
    snapshot_ref: str
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class ExecutionSnapshot:
    """单次运行会话快照，临时内存存储，仅内存，进程销毁丢失，契约来源 error_memory_contract.md 2.1"""
    snapshot_id: str                             # 必填，上层接口层生成传入
    spec_raw: str                                 # 用户原始输入文本
    workflow_input: Optional[Dict[str, Any]]       # 用户传入自定义workflow，None=默认
    trace_id: Optional[str] = None                # 请求透传trace_id，可选
    spec_parsed: Optional[Dict[str, Any]] = None  # 解析后的DesignSpec，报错也保留半成品
    tasks_partial: Optional[List[Dict[str, Any]]] = None # 部分生成任务
    result_full: Optional[Dict[str, Any]] = None   # 成功完整结果；失败为None
    warnings: List[Dict[str, Any]] = field(default_factory=list)
    attempts: List[AttemptRecord] = field(default_factory=list)  # P4运行时每次任务尝试结束append
    timestamp: float = field(default_factory=time.time)


class SessionMemory:
    """全局会话记忆对象，服务端内存，重启丢失；仅保存最近一次快照"""
    def __init__(self):
        self.latest_snapshot: Optional[ExecutionSnapshot] = None

    def save_snapshot(self, snap: ExecutionSnapshot):
        self.latest_snapshot = snap

    def get_latest(self) -> Optional[ExecutionSnapshot]:
        return self.latest_snapshot


@dataclass
class WrappedError:
    """对外输出统一错误结构体，严格匹配API接口契约 error_memory_contract.md 2.3"""
    code: str
    message: str
    details: Dict[str, Any]
    http_status: int

    def to_dict(self) -> dict:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details
            }
        }


class ErrorMemoryHandler:
    @staticmethod
    def wrap_exception(exc: Exception, partial_snapshot: Optional[ExecutionSnapshot] = None) -> WrappedError:
        """
        将引擎异常转换为对外API返回格式
        partial_snapshot：传入当前半成品快照，把中间现场放入details
        """
        if isinstance(exc, WorkflowEngineBaseError):
            details = dict(exc.details)
            # 半成品标记恒定输出：有快照按实际回填，无快照时为 False，前端无需判空
            details["has_partial_spec"] = (
                partial_snapshot.spec_parsed is not None if partial_snapshot else False
            )
            details["has_partial_tasks"] = (
                partial_snapshot.tasks_partial is not None if partial_snapshot else False
            )
            return WrappedError(
                code=exc.code,
                message=exc.message,
                details=details,
                http_status=exc.http_status
            )
        else:
            # 非业务异常：对外不暴露堆栈，完整堆栈经 logging 输出到服务端日志
            logger.exception("未处理的内部异常：%r", exc)
            return WrappedError(
                code="INTERNAL_ERROR",
                message="服务器内部错误，请稍后重试或联系负责人",
                details={},
                http_status=500
            )


# 全局单例，API层直接导入使用；注意：并发多请求场景会覆盖，演示环境串行使用
global_session_memory = SessionMemory()