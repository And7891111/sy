"""P5-10 运行报告生成器。

复用 P1 契约数据结构（RunRecord / NodeRunRecord / RuntimeEvent / TaskGraph）
生成 Markdown 运行报告，包含任务状态统计、耗时、失败节点与追踪链路。
支持控制台输出与导出 report.md 文件；数据缺失时给出友好提示而不崩溃。

使用示例：
    from orchestrator.core.events import EventJournal
    from orchestrator.core.run_records import RunRecorder, RunOutcome
    from orchestrator.report.run_report import build_report, print_report, write_report

    journal = EventJournal()
    recorder = RunRecorder(journal)
    recorder.start_run("R-001", "G-001", "1.0")
    # ... 执行节点（start_node / finish_node）...
    run = recorder.finish_run("R-001", RunOutcome.COMPLETED)
    events = journal.list_for_run("R-001")

    markdown = build_report(run, events)
    print_report(markdown)
    path = write_report(markdown)  # artifacts/reports/report.md

命令行：
    python orchestrator/report/run_report.py            # 查看用法
    python orchestrator/report/run_report.py --example  # 用演示数据输出到控制台
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterable, Optional, Tuple

DEFAULT_OUTPUT = Path("artifacts/reports/report.md")


class ReportDataError(ValueError):
    """运行数据缺失或结构不符合契约时抛出，便于调用方给出友好提示。"""


def _value(obj: Any, attr: str, default: Any = None) -> Any:
    return getattr(obj, attr, default)


def _enum_value(value: Any) -> Any:
    if value is None:
        return None
    return getattr(value, "value", value)


def _parse_time(value: Any) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value
    text = str(value)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except (ValueError, TypeError):
        return None


def _duration(start: Any, end: Any) -> str:
    started = _parse_time(start)
    finished = _parse_time(end)
    if started is None or finished is None:
        return "未知"
    seconds = (finished - started).total_seconds()
    if seconds < 0:
        return "未知"
    return f"{seconds:.3f}s"


def _fmt_time(value: Any) -> str:
    parsed = _parse_time(value)
    if parsed is None:
        return str(value) if value else "-"
    return parsed.isoformat()


def _md(value: Any) -> str:
    if value is None:
        return "-"
    text = str(_enum_value(value)).replace("|", "\\|").replace("\n", " ")
    return text if text else "-"


def _summary(data: Any, limit: int = 60) -> str:
    if data is None:
        return "-"
    if isinstance(data, dict):
        parts = []
        for key, item in data.items():
            text = str(_enum_value(item))
            if len(text) > limit:
                text = text[:limit] + "…"
            parts.append(f"{key}={text}")
        return _md("；".join(parts)) if parts else "-"
    return _md(str(data)[:limit])


def _as_list(value: Any, field_name: str) -> list:
    if value is None:
        return []
    try:
        return list(value)
    except TypeError as exc:
        raise ReportDataError(f"{field_name} 不是可迭代对象，无法生成报告") from exc


def build_report(run: Any, events: Optional[Iterable[Any]] = None,
                 graph: Any = None) -> str:
    """根据契约数据对象生成 Markdown 报告文本。

    Args:
        run: RunRecord 对象（必填）。
        events: RuntimeEvent 可迭代对象，通常来自 EventJournal.list_for_run()。
        graph: TaskGraph 对象，可选；用于补充任务标题与预期产物。

    Returns:
        Markdown 格式字符串。

    Raises:
        ReportDataError: run 缺失或关键字段不可用时抛出。
    """
    if run is None:
        raise ReportDataError(
            "缺少 RunRecord：请先通过 RunRecorder.start_run()/finish_run() 获取运行记录"
        )
    run_id = _value(run, "run_id")
    if not run_id:
        raise ReportDataError("RunRecord 缺少 run_id 字段，无法生成报告")

    node_runs = _as_list(_value(run, "node_runs", ()), "RunRecord.node_runs")
    event_list = _as_list(events, "events")
    try:
        event_list.sort(key=lambda item: _value(item, "sequence", 0) or 0)
    except TypeError as exc:
        raise ReportDataError("events 中存在无法比较的 sequence 字段") from exc

    events_by_task: dict = {}
    for event in event_list:
        task_id = _value(event, "task_id")
        if task_id:
            events_by_task.setdefault(task_id, []).append(
                _value(event, "sequence", "-")
            )

    task_meta: dict = {}
    if graph is not None:
        by_id = _value(graph, "by_id")
        if by_id is not None:
            task_meta = dict(by_id)
        else:
            for task in _as_list(_value(graph, "tasks", ()), "TaskGraph.tasks"):
                task_id = _value(task, "task_id")
                if task_id:
                    task_meta[task_id] = task

    status = _enum_value(_value(run, "status")) or "UNKNOWN"
    counts: dict = {}
    failed_nodes = []
    for node in node_runs:
        outcome = _enum_value(_value(node, "outcome")) or "IN_PROGRESS"
        counts[outcome] = counts.get(outcome, 0) + 1
        if outcome == "FAILED":
            failed_nodes.append(node)

    lines = [
        f"# 运行报告：{_md(run_id)}",
        "",
        "## 1. 基本信息",
        "",
        "| 字段 | 值 |",
        "| --- | --- |",
        f"| 运行编号 | {_md(run_id)} |",
        f"| 图编号 | {_md(_value(run, 'graph_id'))} |",
        f"| 图版本 | {_md(_value(run, 'graph_version'))} |",
        f"| 运行状态 | {_md(status)} |",
        f"| 创建时间 | {_fmt_time(_value(run, 'created_at'))} |",
        f"| 结束时间 | {_fmt_time(_value(run, 'finished_at'))} |",
        f"| 总耗时 | {_duration(_value(run, 'created_at'), _value(run, 'finished_at'))} |",
        f"| 节点尝试数 | {len(node_runs)} |",
        f"| 事件数 | {len(event_list)} |",
        "",
        "## 2. 任务状态统计",
        "",
        "| 结果 | 数量 |",
        "| --- | --- |",
    ]
    if counts:
        for outcome, count in sorted(counts.items()):
            lines.append(f"| {_md(outcome)} | {count} |")
    else:
        lines.append("| 无节点记录 | 0 |")

    lines += [
        "",
        "## 3. 节点耗时",
        "",
        "| 任务编号 | 尝试序号 | 开始 | 结束 | 耗时 | 结果 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for node in node_runs:
        lines.append(
            "| {task} | {attempt} | {start} | {end} | {cost} | {outcome} |".format(
                task=_md(_value(node, "task_id")),
                attempt=_md(_value(node, "attempt_no")),
                start=_fmt_time(_value(node, "started_at")),
                end=_fmt_time(_value(node, "finished_at")),
                cost=_duration(_value(node, "started_at"), _value(node, "finished_at")),
                outcome=_md(_enum_value(_value(node, "outcome")) or "IN_PROGRESS"),
            )
        )

    lines += ["", "## 4. 失败节点", ""]
    if failed_nodes:
        for node in failed_nodes:
            lines.append(
                f"- **{_md(_value(node, 'task_id'))}** 第 "
                f"{_md(_value(node, 'attempt_no'))} 次尝试："
                f"{_summary(_value(node, 'error'))}"
            )
    else:
        lines.append("- 无失败节点")

    lines += [
        "",
        "## 5. 追踪链路",
        "",
        "| 任务编号 | 标题 | 预期产物 | 尝试 | 结果 | 事件序号 | 摘要 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for node in node_runs:
        task_id = _value(node, "task_id")
        meta = task_meta.get(task_id)
        summary = _value(node, "result") or _value(node, "error")
        lines.append(
            "| {task} | {title} | {deliverable} | {attempt} | {outcome} | {seq} | {summary} |".format(
                task=_md(task_id),
                title=_md(_value(meta, "title")) if meta else "-",
                deliverable=_md(_value(meta, "deliverable")) if meta else "-",
                attempt=_md(_value(node, "attempt_no")),
                outcome=_md(_enum_value(_value(node, "outcome")) or "IN_PROGRESS"),
                seq=_md(", ".join(str(item) for item in events_by_task.get(task_id, []))),
                summary=_summary(summary),
            )
        )

    lines += [
        "",
        "## 6. 事件时间线",
        "",
        "| 序号 | 事件类型 | 任务 | 时间 | 附加数据 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for event in event_list:
        lines.append(
            "| {seq} | {kind} | {task} | {time} | {payload} |".format(
                seq=_md(_value(event, "sequence")),
                kind=_md(_enum_value(_value(event, "event_type"))),
                task=_md(_value(event, "task_id")),
                time=_fmt_time(_value(event, "timestamp")),
                payload=_summary(_value(event, "payload")),
            )
        )

    return "\n".join(lines) + "\n"


def print_report(markdown: str) -> None:
    """将报告输出到控制台。"""
    if markdown is None:
        raise ReportDataError("报告内容为空，无法输出到控制台")
    print(markdown)


def write_report(markdown: str, path: Optional[Any] = None) -> Path:
    """将报告导出为 Markdown 文件，默认 artifacts/reports/report.md。"""
    if markdown is None:
        raise ReportDataError("报告内容为空，无法导出文件")
    target = Path(path) if path is not None else DEFAULT_OUTPUT
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(str(markdown), encoding="utf-8")
    return target


def generate_report(run: Any, events: Optional[Iterable[Any]] = None,
                    graph: Any = None, *, output: Optional[Any] = None,
                    export: bool = False, to_console: bool = True
                    ) -> Tuple[str, Optional[Path]]:
    """一次调用完成生成、控制台输出与可选文件导出。"""
    markdown = build_report(run, events, graph)
    if to_console:
        print_report(markdown)
    target = write_report(markdown, output) if export else None
    return markdown, target


def _example_data() -> Tuple[Any, list]:
    """仅用于命令行演示的最小样例，字段与 P1 契约一致。"""
    run = SimpleNamespace(
        run_id="R-DEMO-001",
        graph_id="G-DEMO-001",
        graph_version="1.0",
        status="COMPLETED",
        created_at="2026-11-22T09:00:00.000Z",
        finished_at="2026-11-22T09:00:10.000Z",
        node_runs=(
            SimpleNamespace(
                run_id="R-DEMO-001", task_id="T-01", attempt_no=1,
                input_snapshot={"spec": "demo"},
                started_at="2026-11-22T09:00:01.000Z",
                outcome="SUCCEEDED",
                finished_at="2026-11-22T09:00:05.000Z",
                result={"artifact": "artifacts/docs/api.md"}, error=None,
            ),
        ),
    )
    events = [
        SimpleNamespace(
            event_id="R-DEMO-001-000001", run_id="R-DEMO-001", sequence=1,
            event_type="RUN_STARTED", timestamp="2026-11-22T09:00:00.000Z",
            task_id=None, payload={"graph_id": "G-DEMO-001"},
        ),
        SimpleNamespace(
            event_id="R-DEMO-001-000002", run_id="R-DEMO-001", sequence=2,
            event_type="RUN_COMPLETED", timestamp="2026-11-22T09:00:10.000Z",
            task_id=None, payload={},
        ),
    ]
    return run, events


def main(argv: Optional[list] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if "--example" in args:
        run, events = _example_data()
        markdown = build_report(run, events)
        print_report(markdown)
        return 0

    print("P5-10 运行报告生成器")
    print("RunRecord 保存在进程内存中，命令行无法直接读取；请通过 Python API 调用：")
    print("  from orchestrator.report.run_report import build_report, print_report, write_report")
    print("  markdown = build_report(run, journal.list_for_run(run.run_id), graph)")
    print("  print_report(markdown)")
    print("  write_report(markdown)  # artifacts/reports/report.md")
    print("查看演示输出：python orchestrator/report/run_report.py --example")
    return 0


if __name__ == "__main__":
    sys.exit(main())
