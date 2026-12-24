"""Command line entry point for the P6 skeleton."""

from __future__ import annotations

import argparse
import json
import runpy
from pathlib import Path
from typing import Sequence

from .api import DEFAULT_PORT, serve
from .ingest import ingest_demo
from .readiness import check_submission
from .store import P6Store
from .verify import verify_p6


def _print(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="p6", description="P6 集成骨架")
    sub = parser.add_subparsers(dest="command", required=True)

    init_cmd = sub.add_parser("init-db", help="初始化 SQLite 数据库")
    init_cmd.add_argument("--db", default=None)

    ingest_cmd = sub.add_parser("ingest-demo", help="运行 P1 demo 并写入 P6 数据库")
    ingest_cmd.add_argument("--db", default=None)

    serve_cmd = sub.add_parser("serve", help="启动 P6 API 与静态前端")
    serve_cmd.add_argument("--db", default=None)
    serve_cmd.add_argument("--host", default="127.0.0.1")
    serve_cmd.add_argument("--port", type=int, default=DEFAULT_PORT)
    serve_cmd.add_argument("--open", action="store_true", help="启动后打开浏览器")

    verify_cmd = sub.add_parser("verify", help="自检 P6 持久化与 demo 摄入")
    verify_cmd.add_argument("--db", default=None)

    readiness_cmd = sub.add_parser("readiness", help="检查课程大作业送检材料与证据")
    readiness_cmd.add_argument("--root", default=None)

    sub.add_parser("package", help="生成 P6 发布包")

    args = parser.parse_args(argv)

    if args.command == "init-db":
        store = P6Store(args.db)
        _print({"ok": True, "db": str(store.db_path), "counts": store.counts()})
        store.close()
        return

    if args.command == "ingest-demo":
        store = P6Store(args.db)
        summary = ingest_demo(store)
        _print({"ok": True, "run_id": summary["run_id"], "counts": store.counts()})
        store.close()
        return

    if args.command == "serve":
        store = P6Store(args.db)
        serve(
            store,
            host=args.host,
            port=args.port,
            open_browser=args.open,
        )
        return

    if args.command == "verify":
        _print(verify_p6(args.db))
        return

    if args.command == "readiness":
        result = check_submission(args.root) if args.root else check_submission()
        _print(result)
        if not result["ok"]:
            raise SystemExit(1)
        return

    if args.command == "package":
        script = Path(__file__).resolve().parents[1] / "scripts" / "package_release.py"
        runpy.run_path(str(script), run_name="__main__")
        return

    parser.error(f"未知命令：{args.command}")


if __name__ == "__main__":
    main()
