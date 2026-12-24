from __future__ import annotations

import json
from pathlib import Path

from p6.readiness import README_SECTIONS, REQUIRED_DOCS, check_submission


def _candidate(tmp_path: Path) -> Path:
    for relative in (*REQUIRED_DOCS, "docs/evidence/browser-e2e.json"):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if relative == "README.md":
            path.write_text("\n".join(README_SECTIONS), encoding="utf-8")
        elif relative == "docs/evidence/browser-e2e.json":
            path.write_text(json.dumps({"ok": True}), encoding="utf-8")
        else:
            path.write_text("# 文档\n", encoding="utf-8")
    evidence = {
        "status": "passed",
        "steps": {
            "python_tests": {"ok": True},
            "node_tests": {"ok": True},
            "p6_verify": {"ok": True},
            "browser_e2e": {"ok": True},
        },
    }
    (tmp_path / "docs/evidence/verification.json").write_text(
        json.dumps(evidence), encoding="utf-8"
    )
    (tmp_path / ".env.example").write_text(
        "LLM_API_KEY=your-api-key-here\n", encoding="utf-8"
    )
    return tmp_path


def test_complete_candidate_passes_course_readiness(tmp_path):
    result = check_submission(_candidate(tmp_path))
    assert result["ok"] is True
    assert result["status"] == "passed"
    assert all(item["ok"] for item in result["checks"])


def test_secret_file_stale_readme_and_failed_evidence_block_submission(tmp_path):
    root = _candidate(tmp_path)
    (root / ".env").write_text("LLM_API_KEY=sk-real-looking-secret-value-1234567890\n")
    readme = root / "README.md"
    readme.write_text(
        readme.read_text(encoding="utf-8") + "\n真实业务 API 联调待完成\n",
        encoding="utf-8",
    )
    evidence_path = root / "docs/evidence/verification.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence["steps"]["browser_e2e"]["ok"] = False
    evidence_path.write_text(json.dumps(evidence), encoding="utf-8")

    result = check_submission(root)
    failed = {item["name"] for item in result["checks"] if not item["ok"]}
    assert result["ok"] is False
    assert "工作区无真实密钥文件" in failed
    assert "README 无旧版过期口径" in failed
    assert "自动化与浏览器验证证据" in failed
