"""Review findings and scoped ledger repairs."""

import ast
from difflib import unified_diff
from uuid import uuid4

from .product_delivery import digest_files, verify_product


FINDINGS = {
    "api": ("后端 · 金额下限失效", "rules.py", "AC-BOUNDARY", "API Worker"),
    "ui": ("前端 · 草稿编辑发错请求方法", "index.html", "UI-METHOD", "Web Worker"),
    "docs": ("交付 · 复验命令有误", "DESIGN.md", "DOC-VERIFY", "交付 Worker"),
}
UI_METHOD = 'editing ? "PATCH" : "POST"'
VERIFY_COMMAND = "python app.py --verify"


def _amount_guard(source, enabled):
    policy = next(node for node in ast.parse(source).body if isinstance(node, ast.Assign) and
                  len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "VALIDATED")
    current = ast.literal_eval(policy.value)
    updated = tuple(dict.fromkeys((*current, "amount"))) if enabled else tuple(value for value in current if value != "amount")
    return source.replace(f"VALIDATED = {current!r}", f"VALIDATED = {updated!r}", 1)


def inject_mixed(files):
    replacements = {"index.html": (UI_METHOD, UI_METHOD.replace("PATCH", "PUT")),
                    "DESIGN.md": (VERIFY_COMMAND, "python app.py --check")}
    changed = {**files, "rules.py": _amount_guard(files["rules.py"], False)}
    for path, (source, target) in replacements.items():
        changed[path] = changed[path].replace(source, target, 1)
    return changed


def checks_for(files):
    api = verify_product(files, "normal", ())
    ui = UI_METHOD in files["index.html"] and "/api/entries/" in files["index.html"]
    docs = VERIFY_COMMAND in files["DESIGN.md"] and '"--verify"' in files["app.py"]
    return [*api, {"acceptance_id": "UI-METHOD", "name": "草稿编辑 HTTP 契约",
                   "expected": "PATCH /api/entries/{id}", "actual": "PATCH /api/entries/{id}" if ui else "编辑请求不匹配",
                   "passed": ui},
            {"acceptance_id": "DOC-VERIFY", "name": "交付文档复验命令",
             "expected": VERIFY_COMMAND, "actual": VERIFY_COMMAND if docs else "命令与 CLI 不一致", "passed": docs}]


def finding(origin, *, title, category, owner, path="", check=None, evidence=None):
    return {"id": "DEF-" + uuid4().hex[:10], "status": "OPEN", "origin": origin, "title": title,
            "category": category, "owner": owner, "file": path, "check": check, "evidence": evidence}


def collect(checks, artifact_id):
    failed = {check["acceptance_id"]: check for check in checks if not check["passed"]}
    if not failed:
        return []
    by_check = {value[2]: (category, *value) for category, value in FINDINGS.items()}
    findings = []
    for check_id, check in failed.items():
        target = by_check.get(check_id)
        if target:
            category, title, path, _, owner = target
            findings.append(finding("machine", title=title, category=category, owner=owner, path=path,
                                    check=check_id, evidence={"artifact": artifact_id, "result": check}))
        else:
            findings.append(finding("machine", title=check["name"], category="qa", owner="QA", check=check_id,
                                    evidence={"artifact": artifact_id, "result": check}))
    return findings


def scoped_fix(files, issue):
    path = issue["file"]
    before = files[path]
    if path == "rules.py":
        # Isolate one guard and retain every other field policy from the current file.
        after = _amount_guard(before, True)
    elif path == "index.html":
        after = before.replace(UI_METHOD.replace("PATCH", "PUT"), UI_METHOD, 1)
    else:
        after = before.replace("python app.py --check", VERIFY_COMMAND, 1)
    edited = {**files, path: after}
    hashes = digest_files(edited)
    patch = "".join(unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                 fromfile=f"a/{path}", tofile=f"b/{path}"))
    return edited, hashes, patch
