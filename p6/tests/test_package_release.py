"""The course release archive must never contain local secrets or runtime data."""

from __future__ import annotations

import importlib.util
import zipfile
from pathlib import Path


def _load_packager():
    path = Path(__file__).resolve().parents[2] / "scripts" / "package_release.py"
    spec = importlib.util.spec_from_file_location("taskflow_package_release", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_release_contains_source_and_examples_but_no_secrets_or_runtime_data(
    tmp_path, monkeypatch
):
    project = tmp_path / "project"
    project.mkdir()
    files = {
        "README.md": "# Taskflow\n",
        ".env.example": "LLM_API_KEY=your-api-key-here\n",
        ".env": "LLM_API_KEY=real-secret\n",
        ".env.local": "LLM_API_KEY=another-secret\n",
        "app.py": "print('ok')\n",
        "data/p6.sqlite3": "database",
        "data/taskflow.db": "database",
        "artifacts/deliverables/demo/app.py": "generated",
        "node_modules/pkg/index.js": "dependency",
        "logs/run.log": "log",
    }
    for relative, content in files.items():
        target = project / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    packager = _load_packager()
    monkeypatch.setattr(packager, "ROOT", project)
    monkeypatch.setattr(packager, "RELEASE_DIR", project / "release")

    archive = packager.build_release()
    with zipfile.ZipFile(archive) as bundle:
        names = set(bundle.namelist())

    assert "README.md" in names
    assert ".env.example" in names
    assert "app.py" in names
    assert "README-DEMO.txt" in names
    assert not {
        ".env",
        ".env.local",
        "data/p6.sqlite3",
        "data/taskflow.db",
        "artifacts/deliverables/demo/app.py",
        "node_modules/pkg/index.js",
        "logs/run.log",
    } & names
