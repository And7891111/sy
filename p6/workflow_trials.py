"""Versioned workflow rehearsals using deterministic planning checks."""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
from uuid import uuid4

from .acceptance_suite import FIXTURES, SUITE_ID, run_campus_registration


def now():
    return datetime.now(timezone.utc).isoformat()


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
            node = record["nodes"][node_id]
            evidence = node.setdefault("reviews", [])
            if any(item["review_id"] == review["review_id"] for item in evidence):
                return record
            evidence.append({key: review.get(key) for key in
                             ("review_id", "role", "status", "model", "duration_ms", "usage", "result", "error")})
            self.event(record, "MODEL_REVIEW_RECORDED", node_id, review_id=review["review_id"],
                       outcome=review["status"])
            db.execute("UPDATE workflow_trials SET updated_at=?, record=? WHERE id=?",
                       (now(), encode(record), trial_id))
            return record

    def act(self, trial_id, action, expected_seq, fixture=None):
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
                accepted = action == "approve"
                record["nodes"][key].update(status="PASSED" if accepted else "REJECTED",
                                             finished_at=now())
                record["status"] = "RUNNING" if accepted else "REJECTED"
                self.event(record, "APPROVED" if accepted else "REJECTED", key)
            elif action == "retry_test" and status == "FAILED_TEST":
                if fixture not in FIXTURES:
                    raise ValueError("请选择测试数据集")
                key = record["failed_node"]
                self.event(record, "TEST_RETRY", key, fixture=fixture)
                self.run_test(record, key, fixture)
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
                self.event(record, "HUMAN_GATE", key)
                break
            if task.get("test_suite") == SUITE_ID:
                self.run_test(record, key, record.get("fixture", "healthy"))
                if record["status"] == "FAILED_TEST":
                    break
                continue
            node.update(status="PASSED", finished_at=now(),
                        evidence="依赖已通过，角色与计划交付物已登记。")
            self.event(record, "NODE_CHECKED", key)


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
