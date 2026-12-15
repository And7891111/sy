"""Self-check command for the P6 skeleton."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .ingest import ingest_demo
from .store import P6Store


def verify_p6(db_path: str | Path | None = None) -> dict[str, Any]:
    store = P6Store(db_path)
    try:
        summary = ingest_demo(store)
        run_id = str(summary["run_id"])
        counts = store.counts()
        events = store.list_events(run_id)
        snapshot = store.get_snapshot(run_id)

        problems: list[str] = []
        if counts["runs"] < 1:
            problems.append("runs 表为空")
        if counts["nodes"] < 1:
            problems.append("nodes 表为空")
        if len(events) < 3:
            problems.append("事件数量不足")
        if counts["artifacts"] < 1:
            problems.append("artifacts 表为空")
        if snapshot is None:
            problems.append("版本快照缺失")
        if not summary.get("report_path"):
            problems.append("demo 报告路径缺失")

        if problems:
            raise RuntimeError("P6 自检失败：" + "；".join(problems))

        return {
            "ok": True,
            "run_id": run_id,
            "counts": counts,
            "event_count": len(events),
            "report_path": summary.get("report_path"),
            "db": str(store.db_path),
        }
    finally:
        store.close()
