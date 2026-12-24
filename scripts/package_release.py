"""Build a clean Taskflow course-demo release archive.

The archive contains source code, documentation and safe configuration
templates only.  Local secrets, databases, generated artifacts, dependency
caches and release output are never packaged.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "release"
VERSION = "1.0.0"
ARCHIVE_NAME = f"taskflow-course-demo-v{VERSION}.zip"

EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    ".pytest_cache",
    "__pycache__",
    "artifacts",
    "data",
    "logs",
    "release",
    "dist",
    "htmlcov",
}
EXCLUDED_FILES = {
    ".env",
    ".env.local",
    ".coverage",
    "coverage.xml",
}
EXCLUDED_SUFFIXES = {
    ".pyc",
    ".log",
    ".db",
    ".db-shm",
    ".db-wal",
    ".sqlite",
    ".sqlite3",
    ".sqlite3-shm",
    ".sqlite3-wal",
}

DEMO_README = """P6 演示包
=========

1. 启动
   Windows: 运行 scripts/start-demo.bat
   macOS/Linux: bash scripts/start-demo.sh
   也可手动运行: python -m p6 serve --port 3000 --open

2. 自检
   python -m p6 verify
   python -m p6 readiness

3. 常用接口
   GET /api/health
   GET /api/runs
   GET /api/runs/R-A3-DEMO
   GET /api/events?run_id=R-A3-DEMO
   GET /api/evidence/search?q=R-A3-DEMO

4. 说明
   - 默认只监听 127.0.0.1。
   - 如需 token，设置环境变量 P6_API_TOKEN 后重新启动。
   - 首次启动会在本机 data/p6.sqlite3 创建演示数据库，重启后仍可查询。
   - 发布包不包含 .env、密钥、数据库、artifacts 或 node_modules。
   - 没有配置 LLM_API_KEY 时，一键脚本会明确使用 local-rule 本地规则模式。
   - 本包用于课程答辩演示，不代表线上生产部署。
"""


def _should_skip(path: Path) -> bool:
    parts = set(path.parts)
    if parts & EXCLUDED_DIRS:
        return True
    if path.name in EXCLUDED_FILES or path.name.startswith(".env.") and path.name != ".env.example":
        return True
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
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
