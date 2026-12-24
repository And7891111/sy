"""Course-submission readiness checks for the Taskflow project.

These checks intentionally target a university software-engineering capstone,
not a commercial production deployment.  They verify that the public entry
documents match the current implementation, local secrets are not shipped,
and recorded verification evidence exists.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]

REQUIRED_DOCS = (
    "README.md",
    "docs/current-architecture.md",
    "docs/quality-standard.md",
    "docs/p6-demo-script.md",
    "docs/test-report.md",
    "docs/team-roles.md",
    "docs/submission-checklist.md",
)

README_SECTIONS = (
    "## 项目定位",
    "## 当前已完成能力",
    "## 当前架构",
    "## 快速开始",
    "## 测试与送检检查",
    "## 真实模型与离线降级",
    "## 固定演示主线",
    "## 数据库与交付物",
    "## 团队分工",
    "## 已知限制",
)

# These statements described an older skeleton and must not return to README.
STALE_README_PHRASES = (
    "真实业务 API 联调待完成",
    "real 模式仍需 P6 完成业务路由联调",
    "P5 默认 mock 数据",
    "前端 real 模式仍需 P5 联调",
)

SECRET_LIKE = re.compile(r"(?:sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{20,})")
PLACEHOLDER_HINTS = ("your", "replace", "example", "placeholder", "api-key-here")


def _check(name: str, ok: bool, detail: str) -> dict[str, Any]:
    return {"name": name, "ok": bool(ok), "detail": detail}


def _active_env_values(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def check_submission(root: str | Path = PROJECT_ROOT) -> dict[str, Any]:
    """Return a structured pass/fail report for final submission."""
    base = Path(root)
    checks: list[dict[str, Any]] = []

    missing = [relative for relative in REQUIRED_DOCS if not (base / relative).is_file()]
    checks.append(
        _check(
            "送检文档齐全",
            not missing,
            "全部存在" if not missing else "缺少：" + "、".join(missing),
        )
    )

    readme_path = base / "README.md"
    readme = readme_path.read_text(encoding="utf-8") if readme_path.is_file() else ""
    missing_sections = [section for section in README_SECTIONS if section not in readme]
    checks.append(
        _check(
            "README 章节完整",
            not missing_sections,
            "全部存在" if not missing_sections else "缺少：" + "、".join(missing_sections),
        )
    )
    stale = [phrase for phrase in STALE_README_PHRASES if phrase in readme]
    checks.append(
        _check(
            "README 无旧版过期口径",
            not stale,
            "未发现过期表述" if not stale else "仍包含：" + "、".join(stale),
        )
    )

    local_secrets = [
        name for name in (".env", ".env.local") if (base / name).exists()
    ]
    checks.append(
        _check(
            "工作区无真实密钥文件",
            not local_secrets,
            "未发现 .env/.env.local"
            if not local_secrets
            else "发现本地密钥文件：" + "、".join(local_secrets),
        )
    )

    example = base / ".env.example"
    example_problem = ""
    if not example.is_file():
        example_problem = "缺少 .env.example"
    else:
        values = _active_env_values(example)
        key = values.get("LLM_API_KEY", "")
        if key and not any(hint in key.lower() for hint in PLACEHOLDER_HINTS):
            example_problem = "LLM_API_KEY 不是占位值"
        if SECRET_LIKE.search(example.read_text(encoding="utf-8")):
            example_problem = "模板中出现疑似真实密钥"
    checks.append(
        _check(
            "环境变量模板安全",
            not example_problem,
            example_problem or ".env.example 仅含占位配置",
        )
    )

    verification_path = base / "docs" / "evidence" / "verification.json"
    verification_problem = ""
    if not verification_path.is_file():
        verification_problem = "缺少 docs/evidence/verification.json"
    else:
        try:
            evidence = json.loads(verification_path.read_text(encoding="utf-8"))
        except ValueError:
            evidence = {}
        if evidence.get("status") != "passed":
            verification_problem = "自动化验证证据未标记 passed"
        steps = evidence.get("steps") or {}
        failed = [
            name
            for name in ("python_tests", "node_tests", "p6_verify", "browser_e2e")
            if (steps.get(name) or {}).get("ok") is not True
        ]
        if failed:
            verification_problem = "验证步骤未通过：" + "、".join(failed)
    checks.append(
        _check(
            "自动化与浏览器验证证据",
            not verification_problem,
            verification_problem or "四类验证均已记录为通过",
        )
    )

    browser_path = base / "docs" / "evidence" / "browser-e2e.json"
    browser_problem = ""
    if not browser_path.is_file():
        browser_problem = "缺少 docs/evidence/browser-e2e.json"
    else:
        try:
            browser = json.loads(browser_path.read_text(encoding="utf-8"))
        except ValueError:
            browser = {}
        if browser.get("ok") is not True:
            browser_problem = "浏览器端到端记录未通过"
    checks.append(
        _check(
            "浏览器端到端证据",
            not browser_problem,
            browser_problem or "页面加载、案例输入与流程图已验证",
        )
    )

    failed_checks = [item for item in checks if not item["ok"]]
    return {
        "ok": not failed_checks,
        "status": "passed" if not failed_checks else "failed",
        "standard": "university-software-engineering-capstone",
        "root": str(base),
        "passed": len(checks) - len(failed_checks),
        "total": len(checks),
        "checks": checks,
    }
