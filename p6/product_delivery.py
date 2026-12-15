"""Materialize, verify and package supported executable project templates."""

from copy import deepcopy
from difflib import unified_diff
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from orchestrator.sandbox.ai_client import AIClient, AIConfig
from orchestrator.sandbox.workspace import RunWorkspace
from .engineering_contract import acceptance_cases, from_spec


def definition(spec, case):
    if case:
        resource = {"chat": "messages", "community": "posts", "game": "state"}[case]
        return {"kind": case, "resource": resource, "title": spec["title"]}
    context = spec.get("context") or {}
    contract = from_spec(spec)
    if contract:
        return {"kind": "contract", "resource": contract["resource"], "title": spec["title"],
                "contract": contract, "mode": context.get("discussion_mode", "local")}
    resource = context.get("api_resource") if isinstance(context, dict) else None
    if resource is None:
        return None
    if not isinstance(resource, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", resource) or resource == "config":
        raise ValueError("资源名须为 1–40 位小写字母、数字、下划线或短横线，且以字母开始；config 为保留名称")
    return {"kind": "crud", "resource": resource, "title": spec["title"]}


def planning_spec(raw, implementation):
    if not implementation:
        return raw
    effective = deepcopy(raw)
    stages = effective["stages"]
    if any(stage.get("stage_id") == "S-BUILD" for stage in stages):
        raise ValueError("S-BUILD 由工作台保留")
    for stage in stages:
        if stage.get("role") in {"tester", "developer"}:
            stage["depends_on"] = [*stage.get("depends_on", []), "S-BUILD"]
    checks = []
    mapped = [item["requirement_id"] for item in effective["requirements"]]
    if (implementation.get("contract") or {}).get("profile") == "ledger":
        checks = ["S-LEDGER-DATA", "S-LEDGER-API"]
        for key, name, artifact in zip(checks, ("验证账本数据模型", "校对页面与业务接口"),
                                       ("SQLite 三表和外键校验", "看板操作和 OpenAPI 契约")):
            stages.append({"stage_id": key, "name": name, "role": "architect", "deliverable": artifact,
                           "depends_on": [], "priority": 1, "requirement_ids": mapped,
                           "acceptance_ids": [], "test_ids": []})
    stages.append({"stage_id": "S-BUILD", "name": "构建可运行应用", "role": "developer",
                   "deliverable": "Python 服务与独立前端", "depends_on": checks, "priority": 1,
                   "requirement_ids": mapped,
                   "acceptance_ids": [], "test_ids": []})
    return effective


def build_node(graph):
    tasks = {task["task_id"]: task for task in graph["tasks"]}
    builders = [key for key, task in tasks.items() if task.get("planning", {}).get("source_stage_id") == "S-BUILD"]
    if len(builders) != 1 or tasks[builders[0]]["role"] != "developer":
        raise ValueError("可执行项目需要一个开发角色的 S-BUILD 构建任务")
    testers = [task for task in tasks.values() if task["role"] == "tester"]
    if not testers or any(builders[0] not in task["dependencies"] for task in testers):
        raise ValueError("可执行项目的测试任务必须直接依赖构建任务")
    return builders[0]


def files_for(implementation):
    directory = Path(__file__).resolve().parent
    if implementation["kind"] == "contract":
        config = {**implementation["contract"], "title": implementation["title"]}
        files = {
            "app.py": (directory / "contract_app.py").read_text(encoding="utf-8"),
            "index.html": (directory / "contract_page.html").read_text(encoding="utf-8"),
            "contract.json": json.dumps(config, ensure_ascii=False, indent=2) + "\n",
            "acceptance.json": json.dumps(acceptance_cases(config), ensure_ascii=False, indent=2) + "\n",
            "README.md": "运行 `python app.py --port 3100`，访问 http://127.0.0.1:3100/。\n"
                         "运行 `python app.py --verify` 复验。应用记录保存在本地 SQLite。\n",
        }
        if config.get("profile") == "ledger":
            files.update({
                "index.html": (directory / "ledger_page.html").read_text(encoding="utf-8"),
                "ledger_service.py": (directory / "ledger_app.py").read_text(encoding="utf-8"),
                "schema.sql": (directory / "ledger_schema.sql").read_text(encoding="utf-8"),
                "openapi.json": (directory / "ledger_openapi.json").read_text(encoding="utf-8"),
                "DESIGN.md": (directory / "ledger_design.md").read_text(encoding="utf-8"),
                "Start_Ledger.bat": "@echo off\ncd /d \"%~dp0\"\n"
                                    "echo Ledger URL: http://127.0.0.1:3100/\n"
                                    "python app.py --port 3100\npause\n",
            })
            files["README.md"] += "\n首页可导入当月样例。草稿 → 入账 → 作废。预算告警、报表和 CSV 仅统计已入账。\n"
        return files
    constants = (f"MODE = {implementation['kind']!r}\nRESOURCE = {implementation['resource']!r}\n"
                 f"TITLE = {implementation['title']!r}\n\n")
    files = {
        "app.py": constants + (directory / "product_app.py").read_text(encoding="utf-8"),
        "index.html": (directory / "product_page.html").read_text(encoding="utf-8"),
        "README.md": f"# {implementation['title']}\n\n"
                     "Run `python app.py --port 3100` and open http://127.0.0.1:3100/.\n\n"
                     "Run `python app.py --verify normal` to repeat the acceptance checks.\n"
                     "The app uses Python's standard library. Example records live in process memory.\n",
    }
    compile(files["app.py"], "app.py", "exec")
    return files


def digest_files(files):
    return {path: sha256(contents.encode("utf-8")).hexdigest() for path, contents in files.items()}


def check_ledger_artifact(files, stage):
    if stage == "S-LEDGER-DATA":
        with sqlite3.connect(":memory:") as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(files["schema.sql"])
            actual = {table: db.execute(f"PRAGMA foreign_key_list({table})").fetchone()[2]
                      for table in ("transactions", "budgets")}
        expected = {"transactions": "categories", "budgets": "categories"}
    else:
        paths = json.loads(files["openapi.json"])["paths"]
        expected = ["/api/categories", "/api/budgets", "/api/entries", "/api/report", "/api/export"]
        actual = [path for path in expected if path in paths and path in files["index.html"]]
    return [{"acceptance_id": stage, "name": "验证冻结设计工件", "actual": actual,
             "expected": expected, "passed": actual == expected}]


def develop_contract(run, task, number, implementation):
    """P4 realizes a reviewed contract; model output is constrained to field policies."""
    baseline = implementation["files"]
    fields = [item["name"] for item in implementation["contract"]["fields"]]
    before = run.get("prior_product", {}).get("files", {}).get("rules.py")
    rework = run.get("active_rework")
    using_model = implementation["mode"] == "model"
    call_id = None
    if using_model:
        config = AIConfig.from_env()
        if not config.api_key:
            raise ValueError("P4 在线执行需要配置模型")
        response, output = AIClient(config=config).call_json(
            "developer", json.dumps({"contract": implementation["contract"], "prior_rules": before,
                                      "feedback": rework if rework else None}, ensure_ascii=False),
            system='根据已确认的契约和返工意见，返回 JSON {"validated_fields":[需要最小值校验的字段名]}。'
                   "所有字段原则上都必须按契约校验。只返回字段名，禁止输出代码或命令。",
            timeout_s=22,
        )
        validated = output.get("validated_fields")
        if not isinstance(validated, list) or not all(isinstance(item, str) and item in fields for item in validated):
            raise ValueError("开发 Agent 返回了契约外的字段")
        fields = list(dict.fromkeys(validated))
        call_id = response.call_id
    if run["fixture"] == "code-defect" and before is None:
        fields = [field for field in fields if field != implementation["contract"]["fields"][0]["name"]]
    after = f"# P4: minimum-value guards derived from the approved contract\nVALIDATED = {tuple(fields)!r}\n"
    patch = "".join(unified_diff((before or "").splitlines(keepends=True), after.splitlines(keepends=True),
                                 fromfile="a/rules.py", tofile="b/rules.py"))
    with TemporaryDirectory(prefix="taskflow-p4-") as directory:
        workspace = RunWorkspace(run["id"], task["task_id"], number, directory).ensure()
        for path, contents in baseline.items():
            workspace.write_text(path, contents)
        if before and patch:
            workspace.write_text("rules.py", before)
            workspace.apply_patch(patch)
        else:
            workspace.write_text("rules.py", after)
        artifacts = {path: workspace.path_of(path).read_text(encoding="utf-8")
                     for path in (*baseline, "rules.py")}
    return artifacts, {"mode": "online-contract" if using_model else "local-contract", "call_id": call_id,
                       "patch": patch, "acceptance_sha256": digest_files(baseline)["acceptance.json"]}


def verify_product(files, fixture, names):
    try:
        with TemporaryDirectory(prefix="taskflow-verify-") as directory:
            app = Path(directory) / "app.py"
            for name, contents in files.items():
                (Path(directory) / name).write_bytes(contents.encode("utf-8"))
            arguments = [] if "acceptance.json" in files else [fixture]
            result = subprocess.run([sys.executable, "-I", str(app), "--verify", *arguments],
                                    capture_output=True, encoding="utf-8", timeout=8, check=False)
        rows = json.loads(result.stdout)
        if result.returncode not in (0, 1) or not isinstance(rows, list) or not rows:
            raise ValueError("invalid verification report")
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return [{"acceptance_id": "BUILD-EXEC", "name": "产物执行",
                 "actual": type(exc).__name__, "expected": "可读取的进程验收报告", "passed": False}]
    return [
        {**row, "acceptance_id": row.get("acceptance_id") or (f"AC-{index}" if index <= len(names) else f"API-{index}"),
         "name": names[index - 1] if names and index <= len(names) else row["name"],
         "input": row.get("input", fixture)}
        for index, row in enumerate(rows, 1)
    ]


def archive_for(run):
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for name, contents in run["product"]["files"].items():
            archive.writestr(name, contents.encode("utf-8"))
        report = {"run_id": run["id"], "version": run["revision"], "version_digest": run["digest"],
                  "sha256": run["product"]["sha256"],
                  "checks": [{"node": node_id, "attempt": attempt["number"], "checks": attempt["artifact"]["checks"]}
                             for node_id, node in run["nodes"].items() for attempt in node["attempts"]
                             if attempt["artifact"].get("product_sha256") and attempt["artifact"]["checks"]]}
        if "acceptance.json" in run["product"]["files"]:
            history = [{"node_id": node_id, "attempt": attempt["number"], **attempt["artifact"]["development"]}
                       for node_id, node in run["nodes"].items() for attempt in node["attempts"]
                       if attempt["artifact"].get("development")]
            report["development"] = history
            archive.writestr("design-spec.json", json.dumps(run["graph"]["spec"], ensure_ascii=False, indent=2))
            archive.writestr("workflow.json", json.dumps({
                key: run["graph"][key] for key in ("tasks", "wbs", "trace")
            }, ensure_ascii=False, indent=2))
            archive.writestr("runtime-events.json", json.dumps(run["events"], ensure_ascii=False, indent=2))
            repairs = [row["patch"] for row in history if row["attempt"] > 1 and row["patch"]]
            if repairs:
                archive.writestr("rework.diff", repairs[-1])
        archive.writestr("verification.json", json.dumps(report, ensure_ascii=False, indent=2))
        issues = run.get("review_issues", [])
        if issues:
            archive.writestr("review-defects.json", json.dumps(
                {"issues": issues, "verification": run.get("review_verification")}, ensure_ascii=False, indent=2))
            lines = ["# REVIEW 缺陷核销记录", "", f"运行 `{run['id']}`",
                     "", "| 缺陷 | 负责人 | 复验项 | 核销人 |", "| --- | --- | --- | --- |"]
            for issue in issues:
                cells = [issue["title"], issue["owner"], issue.get("check") or "人工证据",
                         issue.get("decision", {}).get("operator", "待核销")]
                lines.append("| " + " | ".join(value.replace("|", "\\|").replace("\n", " ") for value in cells) + " |")
            lines.extend(["", "`review-defects.json` 包含初始证据、逐项修补、当前产物散列和回归结果。",
                          "`runtime-events.json` 保存登记、修补、核销及签收顺序。"])
            archive.writestr("REVIEW.md", "\n".join(lines) + "\n")
            patches = [issue["repair"]["patch"] for issue in issues if issue.get("repair", {}).get("patch")]
            if patches:
                archive.writestr("review-repairs.diff", "\n".join(patches))
        if "DESIGN.md" in run["product"]["files"]:
            lines = ["# 预算账本验收记录", "", f"运行编号 `{run['id']}`", "",
                     "| 任务 | 尝试 | 通过 | 失败 |", "| --- | --- | --- | --- |"]
            for batch in report["checks"]:
                passed = sum(check["passed"] for check in batch["checks"])
                lines.append(f"| {batch['node']} | {batch['attempt']} | {passed} | {len(batch['checks']) - passed} |")
            lines.extend(["", "运行 `python app.py --verify` 可在新建的临时数据库中复验。完整的请求、预期和实测结果见 `verification.json`。"])
            archive.writestr("ACCEPTANCE.md", "\n".join(lines) + "\n")
    return output.getvalue()
