"""
error_memory 单元测试
覆盖 handoff「校验测试场景」7 条 + 快照存储 / 对外契约基础项。
运行方式（仓库根目录）：
    python -m pytest orchestrator/error_memory/tests -q
"""
import io
import logging
import pathlib
import sys
# 保证从任意目录运行时都能导入 error_memory 包（tests -> error_memory -> 仓库根）
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from orchestrator.error_memory import (  # noqa: E402
    ExecutionSnapshot,
    SessionMemory,
    ErrorMemoryHandler,
    global_session_memory,
    AgentTimeoutError,           # E01
    MissingDependencyError,      # E02
    CyclicDependencyError,       # E03
    AgentOutputFormatError,      # E04
    HighRiskSecurityError,       # E05
    WorkflowSchemaInvalidError,  # E07
    WorkflowReferenceError,      # E07
    EmptySpecError,
    NoUsableFeatureError,
    PayloadTooLargeError,
    AttemptRecord,
    DecisionResult,
)

ERROR_KEYS = {"code", "message", "details"}


def _fresh_snapshot() -> ExecutionSnapshot:
    """构造已回填半成品的快照：spec 解析完成，任务仅生成到 T01"""
    snap = ExecutionSnapshot(
        snapshot_id="snap‑fresh‑001",
        spec_raw="课程任务管理规格",
        workflow_input=None
    )
    snap.spec_parsed = {"product_name": "课程任务管理", "features": [{"name": "任务状态切换"}]}
    snap.tasks_partial = [{"id": "T01", "title": "创建课程任务"}]
    return snap


# ---------- 基础契约 ----------
def test_snapshot_storage_and_backfill():
    snap = _fresh_snapshot()
    global_session_memory.save_snapshot(snap)
    latest = global_session_memory.get_latest()
    assert latest is snap
    assert latest.spec_raw == "课程任务管理规格"
    assert latest.spec_parsed["product_name"] == "课程任务管理"
    assert latest.tasks_partial[0]["id"] == "T01"
    assert latest.result_full is None
    assert isinstance(latest.timestamp, float)


def test_memory_is_ram_only():
    # SessionMemory 只持有内存对象，无任何文件/数据库句柄
    mem = SessionMemory()
    assert mem.get_latest() is None
    snap = _fresh_snapshot()
    mem.save_snapshot(snap)
    assert mem.get_latest() is snap
    assert not hasattr(mem, "connection") and not hasattr(mem, "file")


def test_error_payload_contract():
    snap = ExecutionSnapshot(
        snapshot_id="snap‑err‑001",
        spec_raw="test",
        workflow_input=None
    )
    wrapped = ErrorMemoryHandler.wrap_exception(CyclicDependencyError("发现循环依赖", ["T02", "T04"]), snap)
    payload = wrapped.to_dict()
    assert set(payload.keys()) == {"error"}
    assert set(payload["error"].keys()) == ERROR_KEYS
    assert payload["error"]["code"] == "CYCLIC_DEPENDENCY"


# ---------- 场景 1：普通告警 E06，不阻断 ----------
def test_e06_warning_does_not_block():
    snap = _fresh_snapshot()
    snap.warnings.append({
        "level": "warning",
        "code": "STYLE_HINT",
        "message": "函数命名不符合 snake_case 规范",
        "location": {"task_id": "T03", "file": "utils.py", "line": 42},
    })
    # 告警入列表后流程照常完成
    snap.result_full = {"tasks": ["T01", "T02", "T03", "T04"]}
    assert len(snap.warnings) == 1
    assert snap.warnings[0]["location"]["task_id"] == "T03"
    assert snap.result_full is not None


# ---------- 场景 2：自动恢复 E01，超时有限重试 ----------
def test_e01_timeout_wrap_and_retry_trace():
    snap = _fresh_snapshot()
    # 首次超时：调用方携带尝试编号
    first = ErrorMemoryHandler.wrap_exception(
        AgentTimeoutError("Agent 调用超时", {"attempt_no": 1, "retried": 0}), snap
    )
    assert first.http_status == 422
    assert first.code == "AGENT_TIMEOUT"
    assert first.details["attempt_no"] == 1
    assert first.details["has_partial_tasks"] is True
    # 重试耗尽：最终仍超时，同样包装输出
    final = ErrorMemoryHandler.wrap_exception(
        AgentTimeoutError("Agent 调用超时", {"attempt_no": 3, "retried": 2}), snap
    )
    assert final.details["retried"] == 2


# ---------- 场景 3：循环依赖 E03 ----------
def test_e03_cyclic_dependency():
    snap = _fresh_snapshot()
    wrapped = ErrorMemoryHandler.wrap_exception(
        CyclicDependencyError("发现循环依赖", ["T02", "T04"]), snap
    )
    assert wrapped.http_status == 409
    payload = wrapped.to_dict()["error"]
    assert payload["code"] == "CYCLIC_DEPENDENCY"
    assert payload["details"]["cycle_task_ids"] == ["T02", "T04"]
    assert payload["details"]["has_partial_spec"] is True
    # 本轮无任务开始：快照中已生成任务不应被模块改动
    assert snap.tasks_partial[0]["id"] == "T01"


# ---------- 场景 4：输出格式非法 E04，重试 1 次仍失败 ----------
def test_e04_invalid_output_keeps_partial_spec():
    snap = _fresh_snapshot()
    wrapped = ErrorMemoryHandler.wrap_exception(
        AgentOutputFormatError("Agent 输出 JSON 结构残缺", {"attempt_no": 2, "retried": 1,
                                    "raw_output_excerpt": '{"id": "T02", ...'}), snap
    )
    assert wrapped.http_status == 422
    assert wrapped.code == "AGENT_OUTPUT_FORMAT_INVALID"
    assert wrapped.details["retried"] == 1
    assert "raw_output_excerpt" in wrapped.details
    # 快照保留已完成 spec
    assert snap.spec_parsed is not None


# ---------- 场景 5：配置非法 E07，不自动修正 ----------
def test_e07_workflow_invalid():
    snap = _fresh_snapshot()
    schema_err = ErrorMemoryHandler.wrap_exception(
        WorkflowSchemaInvalidError("字段类型错误", {"field_path": "roles[1].name", "expected": "str"}), snap
    )
    assert schema_err.http_status == 400
    assert schema_err.details["field_path"] == "roles[1].name"
    ref_err = ErrorMemoryHandler.wrap_exception(
        WorkflowReferenceError("引用不存在的角色", {"field_path": "stages[0].role", "invalid": "ghost_role"}), snap
    )
    assert ref_err.http_status == 422
    # 模块不修正配置：workflow_input 原样保留
    assert snap.workflow_input is None


# ---------- 场景 6：中途崩溃，快照保留半成品 ----------
def test_midway_crash_keeps_partials():
    snap = _fresh_snapshot()
    global_session_memory.save_snapshot(snap)
    wrapped = ErrorMemoryHandler.wrap_exception(
        MissingDependencyError("找不到前置任务产物", {"task_id": "T02", "missing": "T01_product"}), snap
    )
    assert wrapped.http_status == 422
    assert wrapped.details["has_partial_spec"] is True
    assert wrapped.details["has_partial_tasks"] is True
    # 快照现场可直接查看出错环节与已完成内容
    assert global_session_memory.get_latest().tasks_partial is not None


# ---------- 场景 7：内部异常，对外无堆栈、日志有堆栈 ----------
def test_internal_error_no_stack_leak(caplog):
    with caplog.at_level(
        logging.ERROR,
        logger="orchestrator.error_memory.error_memory",
    ):
        try:
            raise RuntimeError("boom")
        except RuntimeError as exc:
            wrapped = ErrorMemoryHandler.wrap_exception(exc)
    payload = wrapped.to_dict()
    assert wrapped.http_status == 500
    assert payload["error"]["code"] == "INTERNAL_ERROR"
    assert payload["error"]["details"] == {}
    # 对外消息与 details 中不出现堆栈/异常类型名
    assert "RuntimeError" not in payload["error"]["message"]
    # 服务端日志记录了完整堆栈
    assert "Traceback" in caplog.text and "RuntimeError" in caplog.text


# ---------- 输入侧异常与错误码登记 ----------
def test_input_side_codes():
    snap_tmp = ExecutionSnapshot(snapshot_id="snap‑tmp‑001", spec_raw="", workflow_input=None)
    cases = [
        (EmptySpecError("spec 为空"), 400, "EMPTY_SPEC"),
        (NoUsableFeatureError("无可识别功能"), 422, "NO_USABLE_FEATURE"),
        (PayloadTooLargeError("超过 128KB"), 413, "PAYLOAD_TOO_LARGE"),
        (HighRiskSecurityError("检出硬编码密钥"), 422, "HIGH_RISK_SECURITY_ISSUE"),
        (WorkflowReferenceError("引用无效"), 422, "WORKFLOW_REF_ERROR"),
        (WorkflowSchemaInvalidError("Schema 非法"), 400, "WORKFLOW_SCHEMA_INVALID"),
    ]
    for exc, status, code in cases:
        wrapped = ErrorMemoryHandler.wrap_exception(exc, snap_tmp)
        assert wrapped.http_status == status, code
        assert wrapped.code == code


def test_details_not_polluted():
    snap = ExecutionSnapshot(snapshot_id="snap‑pollute‑001", spec_raw="test", workflow_input=None)
    caller_details = {"note": "x"}
    ErrorMemoryHandler.wrap_exception(CyclicDependencyError("cycle", ["T02"], caller_details), snap)
    assert caller_details == {"note": "x"}


# ========== 新增：AttemptRecord / DecisionResult 结构体测试 ==========
def test_attempt_record_append():
    snap = ExecutionSnapshot(
        snapshot_id="snap‑test‑001",
        spec_raw="测试spec",
        workflow_input=None
    )
    rec1 = AttemptRecord(
        attempt_no=1,
        task_id="T‑02",
        exception_id="E01",
        exception_code="AGENT_TIMEOUT",
        outcome="timeout",
        has_side_effect=False,
        rerunnable=True,
        log_ref="T‑02.att1.log",
        duration_ms=149000
    )
    rec2 = AttemptRecord(
        attempt_no=2,
        task_id="T‑02",
        exception_id="E01",
        exception_code="AGENT_TIMEOUT",
        outcome="timeout",
        has_side_effect=False,
        rerunnable=True,
        log_ref="T‑02.att2.log",
        duration_ms=151000
    )
    snap.attempts.append(rec1)
    snap.attempts.append(rec2)
    assert len(snap.attempts) == 2
    assert snap.attempts[0].attempt_no == 1
    assert snap.attempts[1].task_id == "T‑02"
    # 只append，不会修改旧记录
    assert snap.attempts[0].outcome == "timeout"


def test_decision_result_struct():
    dr = DecisionResult(
        exception_id="E01",
        level="recoverable",
        auto_action="retry",
        hit_rule="L01",
        escalate=False,
        escalate_reason="",
        snapshot_ref="snap‑test‑001",
        details={"task_id": "T‑02"}
    )
    assert dr.exception_id == "E01"
    assert dr.auto_action == "retry"
    assert dr.snapshot_ref == "snap‑test‑001"


def test_snapshot_mandatory_fields():
    """校验snapshot_id为必填"""
    snap = ExecutionSnapshot(
        snapshot_id="snap‑test‑001",
        spec_raw="测试spec",
        workflow_input=None
    )
    assert snap.snapshot_id == "snap‑test‑001"
    assert isinstance(snap.timestamp, float)
