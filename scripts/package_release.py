"""Build a P6 demo release zip with a one-click start script."""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "release"
VERSION = "0.1.0"
ARCHIVE_NAME = f"agentcode-multiagent-P6-v{VERSION}.zip"

EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    ".pytest_cache",
    "__pycache__",
    "release",
    "dist",
}
EXCLUDED_SUFFIXES = {".pyc", ".log", ".db-shm", ".db-wal"}

DEMO_README = """P6 演示包
=========

1. 启动
   Windows: 双击 scripts/start-demo.bat
   macOS/Linux: bash scripts/start-demo.sh
   也可手动运行: python -m p6 serve --port 3000 --open

2. 自检
   python -m p6 verify

3. 常用接口
   GET /api/health
   GET /api/runs
   GET /api/runs/R-A3-DEMO
   GET /api/events?run_id=R-A3-DEMO
   GET /api/evidence/search?q=R-A3-DEMO

4. 说明
   - 默认只监听 127.0.0.1。
   - 如需 token，设置环境变量 P6_API_TOKEN 后重新启动。
   - 数据保存在 data/p6.sqlite3，重启后仍可查询。
   - 本包用于课程答辩演示，不代表线上生产部署。
"""


def _should_skip(path: Path) -> bool:
    parts = set(path.parts)
    if parts & EXCLUDED_DIRS:
        rel = path.relative_to(ROOT).as_posix()
        if rel == "data/p6.sqlite3":
            return False
        if rel == "artifacts/reports/p1-assignment3-summary.md":
            return False
        return True
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    if path.name.endswith(".sqlite3-shm") or path.name.endswith(".sqlite3-wal"):
        return True
    return False


def build_release() -> Path:
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    archive = RELEASE_DIR / ARCHIVE_NAME
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file() or _should_skip(path):
                continue
            zf.write(path, path.relative_to(ROOT).as_posix())
        zf.writestr("README-DEMO.txt", DEMO_README)
    return archive


if __name__ == "__main__":
    output = build_release()
    print(f"release archive: {output}")
    print(f"size: {output.stat().st_size} bytes")
