"""Build the Taskflow release without local credentials or run data."""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE_DIR = ROOT / "release"
ARCHIVE_NAME = "Taskflow_SE_Workflow_Final.zip"

EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    ".pytest_cache",
    "__pycache__",
    "release",
    "dist",
    "artifacts",
}
EXCLUDED_SUFFIXES = {".pyc", ".log", ".db", ".sqlite", ".sqlite3", ".pem", ".key"}
ARCHIVED_FRONTEND = {
    "frontend/css/integrated-studio.css",
    "frontend/js/integrated-studio.js",
    "frontend/tests/p5-interaction.test.js",
}

def _should_skip(path: Path) -> bool:
    if path.relative_to(ROOT).as_posix() in ARCHIVED_FRONTEND:
        return True
    parts = set(path.relative_to(ROOT).parts)
    if parts & EXCLUDED_DIRS:
        return True
    if path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    if path.name.startswith(".env") and path.name != ".env.example":
        return True
    if path.name.endswith(("-shm", "-wal", "-journal")):
        return True
    return False


def build_release(archive_name: str = ARCHIVE_NAME) -> Path:
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    archive = RELEASE_DIR / archive_name
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file() or _should_skip(path):
                continue
            relative = path.relative_to(ROOT)
            if relative.as_posix() == "frontend/index.html":
                path = ROOT / "frontend" / "workbench.html"
            zf.write(path, (Path(archive.stem) / relative).as_posix())
    return archive


if __name__ == "__main__":
    output = build_release()
    print(f"release archive: {output}")
    print(f"size: {output.stat().st_size} bytes")
