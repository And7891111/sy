"""
error_memory 联调演示脚本
演示完整链路：请求进入 → 建快照 → 逐段回填 → 追加AttemptRecord → 中途抛异常 → 标准化错误输出 → 人工出口。
运行方式（仓库根目录）：
    python -m orchestrator.error_memory.demo
"""
import io
import json
import logging
import pathlib
import sys
# 支持直接以脚本方式运行（内部包使用相对导入，需先把仓库根加入 sys.path）
if __package__ in (None, ""):
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from orchestrator.error_memory import (  # noqa: E402
    ExecutionSnapshot,
    ErrorMemoryHandler,
    global_session_memory,
    CyclicDependencyError,      # E03
    AgentTimeoutError,          # E01
    HighRiskSecurityError,      # E05
    AttemptRecord,
)

SPEC = (
    "# 课程任务管理\n"
    "学生可以创建课程任务并修改完成状态，刷新页面后任务及其状态应保留。\n"
    "- 功能1：创建课程任务\n"
    "- 功能2：修改任务完成状态\n"
)


def parse_spec(spec_raw: str) -> dict:
    """模拟 SpecParser：正常返回 DesignSpec"""
    return {"product_name": "课程任务管理", "features": [{"name": "创建任务"}, {"name": "状态切换"}]}


def build_tasks(spec_parsed: dict) -> list:
    """模拟 PM Agent：生成 T01 草稿（完整流程中还会有 T02–T04）"""
    return [{"id": "T01", "title": "设计数据模型", "role": "后端"}]


def check_dependencies(tasks: list) -> None:
    """模拟 Orchestrator：检测出 T02 依赖 T04、T04 依赖 T02（E03）"""
    raise CyclicDependencyError("检测到循环依赖", cycle_task_ids=["T02", "T04"])


def scene_success_with_warning() -> None:
    """场景 A：E06 普通告警不阻断，正常返回结果 + warnings"""
    print("=" * 62)
    print("场景 A：正常执行 + E06 告警（不阻断）")
    snap = ExecutionSnapshot(
        snapshot_id="snap‑demo‑001",
        spec_raw=SPEC,
        workflow_input=None
    )
    global_session_memory.save_snapshot(snap)
    snap.spec_parsed = parse_spec(snap.spec_raw)          # SpecParser 成功，回填
    snap.tasks_partial = build_tasks(snap.spec_parsed)    # PM Agent 成功，回填
    # 模拟P4运行时追加尝试记录
    snap.attempts.append(AttemptRecord(
        attempt_no=1, task_id="T‑01", exception_id=None, exception_code=None,
        outcome="success", has_side_effect=False, rerunnable=True,
        log_ref="T‑01.att1.log", duration_ms=220
    ))
    snap.warnings.append({                                 # 审查环节产生 E06，不抛异常
        "level": "warning", "code": "STYLE_HINT",
        "message": "函数命名不符合 snake_case 规范",
        "location": {"task_id": "T‑03", "file": "utils.py", "line": 42},
    })
    snap.result_full = {"tasks": ["T01", "T02", "T03", "T04"], "total_days": 12}
    print(f"HTTP 200 | tasks={snap.result_full['tasks']} | warnings={len(snap.warnings)} 条 | attempts={len(snap.attempts)}")
    print(f"  └ 告警内容：{snap.warnings[0]['message']}（{snap.warnings[0]['location']}）")


def scene_cyclic_dependency() -> None:
    """场景 B：E03 循环依赖 → 标准化错误 JSON + 转人工"""
    print("=" * 62)
    print("场景 B：中途异常 E03 循环依赖（直接阻断，转人工）")
    snap = ExecutionSnapshot(
        snapshot_id="snap‑demo‑002",
        spec_raw=SPEC,
        workflow_input=None
    )
    global_session_memory.save_snapshot(snap)
    snap.spec_parsed = parse_spec(snap.spec_raw)
    snap.tasks_partial = build_tasks(snap.spec_parsed)
    try:
        check_dependencies(snap.tasks_partial)            # Orchestrator 抛业务异常
    except Exception as exc:                              # API 层最外层统一捕获
        wrapped = ErrorMemoryHandler.wrap_exception(exc, snap)
    print(f"HTTP {wrapped.http_status}")
    print(json.dumps(wrapped.to_dict(), ensure_ascii=False, indent=2))
    print("快照现场：spec_parsed 已完成；tasks_partial 已生成 "
          f"{[t['id'] for t in snap.tasks_partial] or '无'}")
    print("人工出口：修复依赖后以新尝试编号重跑（新开快照），"
          "或修改 Workflow JSON 重新导入实现长期拦截")


def scene_e01_timeout() -> None:
    """场景 C：E01 Agent调用超时，耗尽重试额度"""
    print("=" * 62)
    print("场景 C：E01 Agent调用超时，重试耗尽，转人工")
    snap = ExecutionSnapshot(
        snapshot_id="snap‑demo‑003",
        spec_raw=SPEC,
        workflow_input=None
    )
    global_session_memory.save_snapshot(snap)
    snap.spec_parsed = parse_spec(snap.spec_raw)
    snap.tasks_partial = build_tasks(snap.spec_parsed)
    # 模拟两次超时尝试记录追加（P4运行时）
    snap.attempts.append(AttemptRecord(
        attempt_no=1, task_id="T‑02", exception_id="E01", exception_code="AGENT_TIMEOUT",
        outcome="timeout", has_side_effect=False, rerunnable=True,
        log_ref="T‑02.att1.log", duration_ms=149000
    ))
    snap.attempts.append(AttemptRecord(
        attempt_no=2, task_id="T‑02", exception_id="E01", exception_code="AGENT_TIMEOUT",
        outcome="timeout", has_side_effect=False, rerunnable=True,
        log_ref="T‑02.att2.log", duration_ms=151000
    ))
    try:
        raise AgentTimeoutError("T‑02逻辑审查调用超时，已用完2次重试额度",
                                details={"task_id":"T‑02","attempt_no":2,"retry_limit":2})
    except Exception as exc:
        wrapped = ErrorMemoryHandler.wrap_exception(exc, snap)
    print(f"HTTP {wrapped.http_status}")
    print(json.dumps(wrapped.to_dict(), ensure_ascii=False, indent=2))
    print(f"快照attempts记录数：{len(snap.attempts)}")


def scene_e05_high_risk() -> None:
    """场景 D：E05高危安全漏洞，直接阻断转人工评审"""
    print("=" * 62)
    print("场景 D：E05高危安全漏洞（硬编码密钥）直接阻断")
    snap = ExecutionSnapshot(
        snapshot_id="snap‑demo‑004",
        spec_raw=SPEC,
        workflow_input=None
    )
    global_session_memory.save_snapshot(snap)
    snap.spec_parsed = parse_spec(snap.spec_raw)
    snap.tasks_partial = build_tasks(snap.spec_parsed)
    snap.attempts.append(AttemptRecord(
        attempt_no=1, task_id="T‑03", exception_id="E05", exception_code="HIGH_RISK_SECURITY_ISSUE",
        outcome="failed", has_side_effect=False, rerunnable=False,
        log_ref="T‑03.att1.log", duration_ms=3100
    ))
    try:
        raise HighRiskSecurityError("检测到硬编码密钥高危漏洞",
                                    details={"task_id":"T‑03","vuln_type":"hardcoded_secret"})
    except Exception as exc:
        wrapped = ErrorMemoryHandler.wrap_exception(exc, snap)
    print(f"HTTP {wrapped.http_status}")
    print(json.dumps(wrapped.to_dict(), ensure_ascii=False, indent=2))


def scene_internal_error() -> None:
    """场景 E：非业务异常 → INTERNAL_ERROR，对外无堆栈，堆栈只进服务端日志"""
    print("=" * 62)
    print("场景 E：内部异常（对外 INTERNAL_ERROR，堆栈仅服务端日志）")
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    logger = logging.getLogger("orchestrator.error_memory.error_memory")
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)
    try:
        raise RuntimeError("boom：模拟未被预料的内部错误")
    except RuntimeError as exc:
        wrapped = ErrorMemoryHandler.wrap_exception(exc)
    logger.removeHandler(handler)
    log_text = stream.getvalue()
    print(f"HTTP {wrapped.http_status} | {json.dumps(wrapped.to_dict(), ensure_ascii=False)}")
    print(f"对外无堆栈：{'RuntimeError' not in wrapped.to_dict()['error']['message']}")
    print(f"服务端日志含堆栈：{'Traceback' in log_text and 'RuntimeError' in log_text}")


if __name__ == "__main__":
    scene_success_with_warning()
    scene_cyclic_dependency()
    scene_e01_timeout()
    scene_e05_high_risk()
    scene_internal_error()
    print("=" * 62)
    print("演示结束：临时记录只存在于内存快照，长期约束由人工修改 Workflow JSON 后重新导入。")
    print("注意：attempt_no为任务重试编号；T‑06退回循环轮数(上限3轮)由P1编排器维护，不属于本模块字段。")
