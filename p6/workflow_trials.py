"""Versioned workflow rehearsals using deterministic planning checks."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
import sqlite3
from uuid import uuid4

from .acceptance_suite import (
    FIXTURES,
    SUITE_ID,
    WORKSPACE_SUITE_ID,
    run_campus_registration,
    run_workspace_checks,
)


def now():
    return datetime.now(timezone.utc).isoformat()


DEV_FALLBACK_ERROR_HINTS = (
    "http 401", "http 402", "http 403", "http 429", "http 500",
    "http 502", "http 503", "http 504", "模型网关", "配额",
    "urlerror", "connection", "timeout", "timed out", "socket",
)


def is_dev_fallback_error(exc):
    """判断是否是模型不可用/配额不足，可用本地规则安全补跑。"""
    details = getattr(exc, "details", None)
    if isinstance(details, dict) and details.get("status_code") in (401, 402, 403, 429, 500, 502, 503, 504):
        return True
    text = (type(exc).__name__ + ": " + str(exc)).lower()
    return any(hint in text for hint in DEV_FALLBACK_ERROR_HINTS)


def dev_agent_available():
    """启动探测结果；显式关闭时返回 False，默认按可用处理。"""
    return os.environ.get("P6_DEV_AGENT_AVAILABLE", "1") != "0"


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def validate_graph(graph):
    if not isinstance(graph, dict) or not isinstance(graph.get("tasks"), list):
        raise ValueError("需要包含 tasks 数组的工作流")
    tasks = graph["tasks"]
    if not 1 <= len(tasks) <= 150 or len(encode(graph).encode()) > 512_000:
        raise ValueError("工作流须包含 1–150 个节点，且大小不超过 512 KB")
    by_id = {}
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError("节点必须是对象")
        for field in ("task_id", "title", "role", "deliverable"):
            if not isinstance(task.get(field), str) or not task[field].strip():
                raise ValueError(f"节点缺少 {field}")
        key = task["task_id"]
        if key in by_id:
            raise ValueError(f"节点编号重复：{key}")
        dependencies = task.get("dependencies")
        if not isinstance(dependencies, list) or not all(isinstance(dep, str) for dep in dependencies):
            raise ValueError(f"{key} 的依赖必须是编号数组")
        if len(set(dependencies)) != len(dependencies):
            raise ValueError(f"{key} 有重复依赖")
        priority = task.get("priority", 10)
        if type(priority) is not int or priority < 0:
            raise ValueError(f"{key} 的优先级须是非负整数")
        suite = task.get("test_suite")
        if suite and (suite != SUITE_ID or task["role"] != "tester"):
            raise ValueError(f"{key} 的测试套件或节点角色无效")
        by_id[key] = task
    for key, task in by_id.items():
        if key in task["dependencies"] or set(task["dependencies"]) - by_id.keys():
            raise ValueError(f"{key} 有自依赖或依赖不存在的节点")
    remaining = set(by_id)
    ordered = []
    while remaining:
        ready = [key for key in remaining if not remaining.intersection(by_id[key]["dependencies"])]
        if not ready:
            raise ValueError("工作流存在循环依赖")
        ordered.extend(sorted(ready, key=lambda key: (by_id[key].get("priority", 10), key)))
        remaining.difference_update(ready)
    return ordered


REVIEW_ROLES = {"requirement": "product", "architect": "architect",
                "decomposer": "pm", "quality-gate": "quality", "qa": "quality"}

VERIFICATION_LEVELS = ("L1", "L2", "L3")
LEVEL_LABELS = {"L1": "静态/规则", "L2": "真实执行与接口", "L3": "独立业务验收"}


def classify_node(node, events=None):
    """按节点已有证据给出诚实验收等级与未验证范围，不含业务假设。"""
    if not isinstance(node, dict):
        return {"level": "L1", "mode": "local-rule", "unverified_scopes": ["节点证据缺失"]}
    evidence = str(node.get("evidence") or "")
    event_types = {item.get("type") for item in (events or []) if isinstance(item, dict)}
    implementation = node.get("implementation") or {}
    gate = node.get("gate") or {}
    attempts = node.get("test_attempts") or []
    passed_attempts = [item for item in attempts if item.get("passed")]

    if ("DEV_FALLBACK" in event_types or "本地规则补跑" in evidence
            or implementation.get("mode") == "local-rule"):
        return {"level": "L1", "mode": "local-rule",
                "unverified_scopes": ["真实开发产物", "业务验收"]}

    if gate.get("decision"):
        if gate.get("evidence_refs"):
            return {"level": "L3", "mode": "human", "unverified_scopes": []}
        return {"level": "L2", "mode": "human", "unverified_scopes": ["人工签收证据"]}

    if passed_attempts:
        scopes = []
        for attempt in passed_attempts:
            for case in attempt.get("cases") or []:
                if case.get("scope") == "compile-only":
                    label = "工作区业务测试（未附带测试文件）"
                    if label not in scopes:
                        scopes.append(label)
        return {"level": "L2", "mode": "real", "unverified_scopes": scopes}

    if implementation.get("mode") == "real":
        return {"level": "L2", "mode": "real", "unverified_scopes": ["工作区测试"]}

    return {"level": "L1", "mode": "local-rule", "unverified_scopes": ["实际代码实现"]}


class WorkflowTrials:
    def __init__(self, db_path):
        self.db_path = db_path
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS workflow_versions (
                id TEXT PRIMARY KEY, graph_key TEXT NOT NULL, revision INTEGER NOT NULL,
                digest TEXT NOT NULL, snapshot TEXT NOT NULL, created_at TEXT NOT NULL,
                UNIQUE(graph_key, revision), UNIQUE(graph_key, digest))""")
            db.execute("""CREATE TABLE IF NOT EXISTS workflow_trials (
                id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES workflow_versions(id),
                state TEXT NOT NULL, updated_at TEXT NOT NULL, record TEXT NOT NULL)""")

    @contextmanager
    def transaction(self, write=True):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def freeze(self, graph):
        validate_graph(graph)
        key = graph.get("graph_id")
        if not isinstance(key, str) or not key.strip() or len(key) > 200:
            raise ValueError("需要有效的工作流编号")
        snapshot = encode(graph)
        digest = hashlib.sha256(snapshot.encode()).hexdigest()
        with self.transaction() as db:
            row = db.execute("SELECT * FROM workflow_versions WHERE graph_key=? AND digest=?", (key, digest)).fetchone()
            if row:
                return self.version(row)
            revision = db.execute("SELECT COALESCE(MAX(revision), 0)+1 FROM workflow_versions WHERE graph_key=?", (key,)).fetchone()[0]
            version_id = "VER-" + uuid4().hex
            db.execute("INSERT INTO workflow_versions VALUES (?, ?, ?, ?, ?, ?)",
                       (version_id, key, revision, digest, snapshot, now()))
            return self.version(db.execute("SELECT * FROM workflow_versions WHERE id=?", (version_id,)).fetchone())

    @staticmethod
    def version(row):
        if row is None:
            raise ValueError("工作流版本不存在")
        version = dict(row)
        version["snapshot"] = json.loads(version["snapshot"])
        return version

    def versions(self):
        with self.transaction(write=False) as db:
            rows = db.execute("SELECT * FROM workflow_versions ORDER BY created_at DESC LIMIT 100")
            return [self.version(row) for row in rows]

    def trials(self):
        with self.transaction(write=False) as db:
            rows = db.execute("""SELECT id, version_id, state AS status, updated_at
                FROM workflow_trials ORDER BY updated_at DESC LIMIT 100""")
            return [dict(row) for row in rows]

    def get(self, trial_id):
        with self.transaction(write=False) as db:
            row = db.execute("SELECT record FROM workflow_trials WHERE id=?", (trial_id,)).fetchone()
            if row is None:
                raise ValueError("试运行不存在")
            return json.loads(row["record"])

    @staticmethod
    def event(record, kind, node_id=None, **details):
        record["events"].append({"seq": len(record["events"]) + 1, "time": now(),
                                 "type": kind, "node_id": node_id, **details})

    @staticmethod
    def _mark_verification(record, node_id):
        node = record["nodes"].get(node_id)
        if isinstance(node, dict):
            node["verification"] = classify_node(node, record["events"])

    def create_trial(self, version_id, fixture="healthy"):
        if not isinstance(version_id, str):
            raise ValueError("请选择锁定版本")
        with self.transaction() as db:
            version = self.version(db.execute("SELECT * FROM workflow_versions WHERE id=?", (version_id,)).fetchone())
            graph = version["snapshot"]
            if fixture not in FIXTURES:
                raise ValueError("未知的测试数据集")
            has_tests = any(task.get("test_suite") == SUITE_ID for task in graph["tasks"])
            if fixture != "healthy" and not has_tests:
                raise ValueError("当前版本未绑定该测试套件")
            record = {
                "id": "TRIAL-" + uuid4().hex, "version_id": version_id,
                "revision": version["revision"], "digest": version["digest"],
                "name": graph.get("name") or version["graph_key"],
                "mode": "acceptance" if has_tests else "rehearsal",
                "fixture": fixture,
                "status": "READY", "created_at": now(), "events": [], "nodes": {},
                "version": version,
            }
            record["nodes"] = {key: {"status": "PENDING"} for key in validate_graph(graph)}
            self.event(record, "TRIAL_CREATED")
            db.execute("INSERT INTO workflow_trials VALUES (?, ?, ?, ?, ?)",
                       (record["id"], version_id, record["status"], now(), encode(record)))
            return record

    def review_input(self, trial_id, node_id):
        record = self.get(trial_id)
        graph = record["version"]["snapshot"]
        task = next((item for item in graph["tasks"] if item["task_id"] == node_id), None)
        role = REVIEW_ROLES.get(task["role"]) if task else None
        if role is None or record["nodes"][node_id]["status"] != "PASSED":
            raise ValueError("请先推进该规划或检查节点")
        brief = graph.get("review_brief")
        if not isinstance(brief, dict) or brief.get("brief_id") != graph.get("brief_id"):
            raise ValueError("该版本缺少需求输入，请从项目输入生成草案并重新锁版")
        context = {
            "trial_id": trial_id, "version_id": record["version_id"], "version_digest": record["digest"],
            "node_id": node_id, "node_title": task["title"], "deliverable": task["deliverable"],
            "dependencies": task["dependencies"], "requirement_ids": task.get("requirement_ids", []),
        }
        return {"role": role, "brief": brief}, context

    def attach_review(self, trial_id, node_id, review):
        with self.transaction() as db:
            row = db.execute("SELECT record FROM workflow_trials WHERE id=?", (trial_id,)).fetchone()
            if row is None:
                raise ValueError("试运行不存在")
            record = json.loads(row["record"])
            context = (review.get("input") or {}).get("workflow_node") or {}
            if (context.get("trial_id"), context.get("version_id"), context.get("node_id")) != (
                trial_id, record["version_id"], node_id
            ):
                raise ValueError("评审与当前运行节点不匹配")
            if context.get("version_digest") != record["digest"]:
                raise ValueError("评审与当前版本摘要不匹配")
            node = record["nodes"][node_id]
            evidence = node.setdefault("reviews", [])
            if any(item["review_id"] == review["review_id"] for item in evidence):
                return record
            item = {key: review.get(key) for key in
                    ("review_id", "role", "status", "model", "duration_ms",
                     "usage", "result", "error")}
            item["version_digest"] = context.get("version_digest")
            evidence.append(item)
            self.event(record, "MODEL_REVIEW_RECORDED", node_id, review_id=review["review_id"],
                       outcome=review["status"])
            db.execute("UPDATE workflow_trials SET updated_at=?, record=? WHERE id=?",
                       (now(), encode(record), trial_id))
            return record

    def act(self, trial_id, action, expected_seq, fixture=None,
            *, operator=None, comment=None, evidence_refs=None, challenge_id=None):
        with self.transaction() as db:
            row = db.execute("SELECT record FROM workflow_trials WHERE id=?", (trial_id,)).fetchone()
            if row is None:
                raise ValueError("试运行不存在")
            record = json.loads(row["record"])
            if type(expected_seq) is not int or expected_seq != len(record["events"]):
                raise ValueError("此记录已更新，请刷新后重试")
            status = record["status"]
            if action == "pause" and status in ("READY", "RUNNING"):
                record["status"] = "PAUSED"
                self.event(record, "PAUSED")
            elif action == "resume" and status == "PAUSED":
                record["status"] = "RUNNING"
                self.event(record, "RESUMED")
            elif action in ("approve", "reject") and status == "WAITING_HUMAN":
                key = record.pop("waiting_node")
                if record.get("require_gate_challenge"):
                    expected = (record.get("gate_challenges") or {}).get(key)
                    consumed = record.setdefault("consumed_challenges", [])
                    if not challenge_id or challenge_id != expected or challenge_id in consumed:
                        raise ValueError("人工门禁缺少有效的一次性确认令牌")
                    consumed.append(challenge_id)
                if evidence_refs is not None and (
                    not isinstance(evidence_refs, list)
                    or not all(isinstance(item, str) for item in evidence_refs)
                ):
                    raise ValueError("证据引用须为字符串数组")
                accepted = action == "approve"
                gate = {"decision": action, "operator": operator, "comment": comment,
                        "evidence_refs": evidence_refs, "decided_at": now(),
                        "challenge_id": challenge_id}
                record["nodes"][key].update(status="PASSED" if accepted else "REJECTED",
                                             finished_at=now(), gate=gate)
                record["status"] = "RUNNING" if accepted else "REJECTED"
                gate_details = {name: value for name, value in (
                    ("operator", operator), ("comment", comment),
                    ("evidence_refs", evidence_refs), ("challenge_id", challenge_id),
                ) if value is not None}
                self.event(record, "APPROVED" if accepted else "REJECTED", key, **gate_details)
                self._mark_verification(record, key)
            elif action == "retry_test" and status == "FAILED_TEST":
                if fixture not in FIXTURES:
                    raise ValueError("请选择测试数据集")
                key = record["failed_node"]
                self.event(record, "TEST_RETRY", key, fixture=fixture)
                self.run_test(record, key, fixture)
                self._mark_verification(record, key)
            elif action == "retry_dev" and status == "FAILED":
                key = record["failed_node"]
                node = record["nodes"][key]
                node["status"] = "PENDING"
                node.pop("implementation", None)
                node.pop("verification", None)
                record.pop("failed_node", None)
                record["status"] = "RUNNING"
                self.event(record, "DEV_RETRY", key)
                self.advance(record)
            elif action == "advance" and status in ("READY", "RUNNING"):
                self.advance(record)
            else:
                raise ValueError("当前状态不支持此操作")
            if all(node["status"] == "PASSED" for node in record["nodes"].values()):
                record["status"] = "COMPLETED"
                self.event(record, "TRIAL_COMPLETED")
            db.execute("UPDATE workflow_trials SET state=?, updated_at=?, record=? WHERE id=?",
                       (record["status"], now(), encode(record), trial_id))
            return record

    def _local_dev_fallback(self, record, node_id, task, reason, error_type="", error=""):
        node = record["nodes"][node_id]
        evidence = ("开发 Agent 不可用（" + reason + "），已按本地规则补跑："
                    "依赖已通过，角色与计划交付物已登记。")
        node.update(status="PASSED", finished_at=now(), evidence=evidence)
        record.pop("failed_node", None)
        record["status"] = "RUNNING"
        self.event(record, "DEV_FALLBACK", node_id, mode="local-rule", reason=reason,
                   error_type=error_type, error=str(error)[:500], verification_level="L1")
        self._mark_verification(record, node_id)

    def advance(self, record):
        tasks = record["version"]["snapshot"]["tasks"]
        nodes = record["nodes"]
        ready = [task for task in tasks if nodes[task["task_id"]]["status"] == "PENDING"
                 and all(nodes[dep]["status"] == "PASSED" for dep in task["dependencies"])]
        record["status"] = "RUNNING"
        for task in sorted(ready, key=lambda item: (item.get("priority", 10), item["task_id"])):
            key = task["task_id"]
            node = nodes[key]
            node.update(started_at=now(), dependencies=task["dependencies"],
                        deliverable=task["deliverable"], requirement_ids=task.get("requirement_ids", []))
            self.event(record, "NODE_STARTED", key)
            if task["role"] == "reviewer":
                node["status"] = "WAITING_HUMAN"
                record["status"] = "WAITING_HUMAN"
                record["waiting_node"] = key
                challenge_id = uuid4().hex
                record.setdefault("gate_challenges", {})[key] = challenge_id
                self.event(record, "HUMAN_GATE", key, challenge_id=challenge_id)
                break
            if task["role"] == "tester" or task.get("test_suite") == SUITE_ID:
                if task.get("test_suite") == SUITE_ID:
                    self.run_test(record, key, record.get("fixture", "healthy"))
                else:
                    workspace_ref = ""
                    for dep in task.get("dependencies", ()):
                        upstream = nodes.get(dep, {})
                        workspace_ref = (upstream.get("implementation") or {}).get("workspace", "")
                        if workspace_ref:
                            break
                    self.run_workspace_test(record, key, workspace_ref)
                if record["status"] == "FAILED_TEST":
                    break
                continue
            evidence = "依赖已通过，角色与计划交付物已登记。"
            if task["role"] == "developer" and os.environ.get("P6_DEV_AGENT") == "1":
                if not dev_agent_available():
                    self._local_dev_fallback(record, key, task, "启动探测失败，已自动降级")
                    continue
                try:
                    from types import SimpleNamespace
                    from orchestrator.sandbox.dev_agent import DevAgent
                    from orchestrator.sandbox.workspace import RunWorkspace

                    agent = DevAgent()
                    proxy = SimpleNamespace(
                        task_id=key, title=task.get("title", ""),
                        role=task.get("role", "developer"),
                        deliverable=task.get("deliverable", ""),
                        requirements=tuple(task.get("requirement_ids", ())),
                        acceptance_criteria=tuple(
                            task.get("acceptance_criteria", ())
                            if isinstance(task.get("acceptance_criteria"), (list, tuple))
                            else [task.get("acceptance_criteria", "")]
                        ),
                        dependencies=tuple(task.get("dependencies", ())),
                        priority=task.get("priority", 10),
                    )
                    workspace = RunWorkspace(
                        run_id=record["id"], task_id=key, attempt_no=1
                    )
                    implementation = agent.implement(
                        proxy, workspace, attempt_no=1,
                        spec_summary=record["version"]["snapshot"].get("name", ""),
                        design_summary=record["version"]["snapshot"].get("graph_id", ""),
                        test_ids=tuple(
                            dep for dep in task.get("dependencies", ())
                            if dep.startswith("TEST-")
                        ),
                    )
                    node["implementation"] = {
                        "mode": implementation.mode,
                        "notes": implementation.notes,
                        "files": [
                            {"path": c.path, "rationale": c.rationale}
                            for c in implementation.files
                        ],
                        "workspace": workspace.ref(workspace.workspace_dir),
                        "usage": dict(implementation.usage),
                    }
                    evidence = "开发 Agent 已生成 " + str(len(implementation.files)) + " 个文件：" + ", ".join(c.path for c in implementation.files[:4])
                    node.update(status="PASSED", finished_at=now(), evidence=evidence)
                    self.event(record, "NODE_CHECKED", key,
                               usage=dict(implementation.usage))
                    self._mark_verification(record, key)
                except Exception as exc:
                    self.event(record, "DEV_FAILED", key,
                               error_type=type(exc).__name__, error=str(exc))
                    if is_dev_fallback_error(exc):
                        self._local_dev_fallback(record, key, task,
                                                 "模型网关拒绝或连接失败",
                                                 type(exc).__name__, str(exc))
                        continue
                    evidence = "开发 Agent 调用失败：" + type(exc).__name__ + ": " + str(exc)
                    node.update(status="FAILED", finished_at=now(), evidence=evidence)
                    record["failed_node"] = key
                    record["status"] = "FAILED"
                    break
            else:
                node.update(status="PASSED", finished_at=now(), evidence=evidence)
                self.event(record, "NODE_CHECKED", key)
                self._mark_verification(record, key)

    def run_test(self, record, node_id, fixture):
        node = record["nodes"][node_id]
        started = now()
        report = run_campus_registration(fixture)
        attempts = node.setdefault("test_attempts", [])
        attempt = {"attempt_no": len(attempts) + 1, "started_at": started,
                   "finished_at": now(), **report}
        attempts.append(attempt)
        node.update(status="PASSED" if report["passed"] else "FAILED_TEST",
                    finished_at=attempt["finished_at"], evidence="报名验收断言报告")
        self.event(record, "TEST_PASSED" if report["passed"] else "TEST_FAILED", node_id,
                   attempt_no=attempt["attempt_no"], fixture=fixture, duration_ms=report["duration_ms"])
        if report["passed"]:
            record.pop("failed_node", None)
            record["status"] = "RUNNING"
        else:
            record["failed_node"] = node_id
            record["status"] = "FAILED_TEST"
        self._mark_verification(record, node_id)

    def run_workspace_test(self, record, node_id, workspace_ref):
        """对开发产物工作区跑真实编译与 pytest，不写假绿灯。"""
        node = record["nodes"][node_id]
        started = now()
        report = run_workspace_checks(workspace_ref)
        attempts = node.setdefault("test_attempts", [])
        attempt = {"attempt_no": len(attempts) + 1, "started_at": started,
                   "finished_at": now(), **report}
        attempts.append(attempt)
        passed_cases = sum(1 for case in report.get("cases", []) if case.get("passed"))
        total_cases = len(report.get("cases", []))
        case_names = "/".join(
            f"{case['name']}:{'通过' if case.get('passed') else '失败'}"
            for case in report.get("cases", [])
        )
        evidence = f"工作区真实验收：{case_names}（{passed_cases}/{total_cases}）"
        if report.get("error"):
            evidence += "；" + report["error"]
        node.update(status="PASSED" if report["passed"] else "FAILED_TEST",
                    finished_at=attempt["finished_at"], evidence=evidence)
        self.event(record, "TEST_PASSED" if report["passed"] else "TEST_FAILED", node_id,
                   attempt_no=attempt["attempt_no"], suite=report["suite"],
                   duration_ms=report["duration_ms"])
        if report["passed"]:
            record.pop("failed_node", None)
            record["status"] = "RUNNING"
        else:
            record["failed_node"] = node_id
            record["status"] = "FAILED_TEST"
        self._mark_verification(record, node_id)


def render_trial_log(trial):
    """Render a real, human-readable log from persisted trial events and node evidence."""
    if not isinstance(trial, dict):
        raise ValueError("缺少试运行记录")
    lines = [
        "[TRIAL]",
        "id=" + str(trial.get("id") or ""),
        "name=" + str(trial.get("name") or ""),
        "status=" + str(trial.get("status") or ""),
        "mode=" + str(trial.get("mode") or ""),
        "fixture=" + str(trial.get("fixture") or ""),
        "revision=" + str(trial.get("revision") or ""),
        "digest=" + str(trial.get("digest") or ""),
        "created_at=" + str(trial.get("created_at") or ""),
        "",
        "[EVENTS]",
    ]
    for event in trial.get("events") or []:
        details = []
        for key in ("node_id", "review_id", "outcome", "attempt_no", "suite", "duration_ms", "fixture"):
            if event.get(key) not in (None, ""):
                details.append(key + "=" + str(event[key]))
        extra = {key: value for key, value in event.items()
                 if key not in {"seq", "time", "type", "node_id", "review_id", "outcome",
                                "attempt_no", "suite", "duration_ms", "fixture"}}
        if extra:
            details.append("detail=" + encode(extra))
        lines.append(" ".join([
            "#" + str(event.get("seq") or ""),
            str(event.get("time") or "-"),
            str(event.get("type") or ""),
        ] + details))

    nodes = trial.get("nodes") or {}
    tasks = ((trial.get("version") or {}).get("snapshot") or {}).get("tasks") or []
    lines.extend(["", "[NODES]"])
    for task in tasks:
        task_id = task.get("task_id")
        node = nodes.get(task_id) or {}
        lines.append(" ".join([
            str(task_id),
            "title=" + str(task.get("title") or ""),
            "role=" + str(task.get("role") or ""),
            "status=" + str(node.get("status") or "PENDING"),
            "started=" + str(node.get("started_at") or "-"),
            "finished=" + str(node.get("finished_at") or "-"),
        ]))
        verification = (node.get("verification") if isinstance(node.get("verification"), dict)
                        else classify_node(node, trial.get("events")))
        lines.append("  verification=" + str(verification.get("level")) +
                     "(mode=" + str(verification.get("mode")) + ")" +
                     " unverified=" + encode(verification.get("unverified_scopes") or []))
        if node.get("evidence"):
            lines.append("  evidence=" + str(node["evidence"]).replace("\n", " "))
        implementation = node.get("implementation") or {}
        if implementation:
            files = ", ".join(str(item.get("path")) for item in implementation.get("files") or [])
            lines.append("  implementation mode=" + str(implementation.get("mode") or "") +
                         " files=" + (files or "-") +
                         " workspace=" + str(implementation.get("workspace") or "-"))
            usage = implementation.get("usage") or {}
            if usage:
                lines.append("  usage=" + encode(usage))
        for attempt in node.get("test_attempts") or []:
            lines.append("  test attempt=" + str(attempt.get("attempt_no")) +
                         " fixture=" + str(attempt.get("fixture") or "") +
                         " passed=" + str(bool(attempt.get("passed"))) +
                         " duration_ms=" + str(attempt.get("duration_ms") or 0))
            for case in attempt.get("cases") or []:
                lines.append("    case " + str(case.get("name") or "") +
                             " passed=" + str(bool(case.get("passed"))) +
                             " expected=" + encode(case.get("expected")) +
                             " actual=" + encode(case.get("actual")))
            if attempt.get("error"):
                lines.append("    error=" + str(attempt["error"]).replace("\n", " "))
        for review in node.get("reviews") or []:
            lines.append("  review id=" + str(review.get("review_id") or "") +
                         " role=" + str(review.get("role") or "") +
                         " status=" + str(review.get("status") or "") +
                         " model=" + str(review.get("model") or "") +
                         " duration_ms=" + str(review.get("duration_ms") or 0))
            result = review.get("result") or {}
            if result.get("summary"):
                lines.append("    summary=" + str(result["summary"]).replace("\n", " "))
            for finding in result.get("findings") or []:
                lines.append("    finding=" + encode(finding))

    passed = sum(1 for node in nodes.values() if node.get("status") == "PASSED")
    unverified = []
    for task in tasks:
        node = nodes.get(task.get("task_id")) or {}
        verification = (node.get("verification") if isinstance(node.get("verification"), dict)
                        else classify_node(node, trial.get("events")))
        for scope in verification.get("unverified_scopes") or []:
            item = str(task.get("task_id")) + ":" + str(scope)
            if item not in unverified:
                unverified.append(item)
    lines.extend([
        "",
        "[SUMMARY]",
        "nodes=" + str(len(nodes)),
        "passed=" + str(passed),
        "events=" + str(len(trial.get("events") or [])),
        "waiting_node=" + str(trial.get("waiting_node") or ""),
        "failed_node=" + str(trial.get("failed_node") or ""),
        "unverified_scopes=" + encode(unverified),
        "",
    ])
    return "\n".join(lines)
