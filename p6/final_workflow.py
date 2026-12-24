"""Final workbench. Frozen P2 plans, transactional dispatch and replayable evidence."""

from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
from threading import Lock, Thread
from time import sleep
from uuid import uuid4
import json

from orchestrator.architecture.models import ConfirmedPrd, RequirementRef
from orchestrator.architecture.service import ArchitectureDesignService
from orchestrator.decomposer.model_gateway import ModelGateway
from orchestrator.decomposer.service import ProductWorkflowService
from orchestrator.decomposer.spec import parse_confirmed_spec
from orchestrator.sandbox.ai_client import AIClient, AIConfig
from orchestrator.sandbox.exceptions import SandboxError

from .final_cases import CASES, acceptance, spec_for
from .product_delivery import archive_for, build_node, check_ledger_artifact, definition, develop_contract, digest_files, files_for, planning_spec, verify_product
from .review_issues import FINDINGS, checks_for, collect, finding, inject_mixed, scoped_fix
from .workflow_trials import WorkflowTrials, encode, now, validate_graph


def _prd(spec):
    return ConfirmedPrd(
        f"PRD-{spec.spec_id}", spec.context.get("prd_version", "1.0"), spec.title,
        tuple(RequirementRef(requirement_id=req.requirement_id, title=req.title,
                             description=req.description, acceptance_ids=req.acceptance_ids)
              for req in spec.requirements),
    )


def build_spec(body):
    title, lines = body.get("title"), body.get("requirements")
    if not isinstance(title, str) or not title.strip() or len(title) > 100:
        raise ValueError("请输入 1–100 字的项目名称")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 15 or any(
        not isinstance(line, str) or not 1 <= len(line.strip()) <= 300 for line in lines
    ):
        raise ValueError("请逐行输入 1–15 条需求，每条最多 300 字")
    criteria = body.get("criteria")
    if criteria is None:
        criteria = [""] * len(lines)
    if not isinstance(criteria, list) or len(criteria) != len(lines) or any(
        not isinstance(value, str) or len(value.strip()) > 4000 for value in criteria
    ):
        raise ValueError("验收条件须与需求逐行对应，每条最多 4000 字")
    requirements = [
        {"requirement_id": f"FR-{i}", "title": line.strip(), "description": criterion.strip() or line.strip(),
         "acceptance_ids": [f"AC-{i}"]}
        for i, (line, criterion) in enumerate(zip(lines, criteria), 1)
    ]
    ids = [row["requirement_id"] for row in requirements]
    ac = [row["acceptance_ids"][0] for row in requirements]
    stages = [{"stage_id": f"S-{i}", "name": req["title"], "role": "developer",
               "deliverable": f"{req['title']} · 实现方案", "depends_on": [],
               "requirement_ids": [req["requirement_id"]], "acceptance_ids": req["acceptance_ids"],
               "test_ids": [f"TEST-{i}"], "acceptance_criteria": [req["description"]]}
              for i, req in enumerate(requirements, 1)]
    stages.extend([
        {"stage_id": "S-QA", "name": "核对交付证据", "role": "tester", "deliverable": "需求覆盖报告",
         "depends_on": [stage["stage_id"] for stage in stages], "requirement_ids": ids, "acceptance_ids": ac},
        {"stage_id": "S-REVIEW", "name": "验收签收", "role": "reviewer", "deliverable": "交付记录",
         "depends_on": ["S-QA"], "requirement_ids": ids, "acceptance_ids": ac},
    ])
    raw = {"spec_id": f"SPEC-{uuid4().hex[:12]}", "title": title.strip(), "description": "；".join(lines),
           "template_id": "TPL-GENERAL", "requirements": requirements, "stages": stages}
    spec = parse_confirmed_spec(raw)
    design = ArchitectureDesignService().create_draft(_prd(spec))
    architecture = asdict(design)
    raw["context"] = {
        "design_id": design.design_id,
        "design_version": design.version,
        "interface_contracts": "\n".join(f"{item.name} · {item.contract}" for item in design.interfaces),
    }
    resource = body.get("api_resource")
    if resource:
        raw["context"]["api_resource"] = resource
        definition(raw, None)
    return {"spec": raw, "design": architecture}


def generate_spec_from_brief(brief):
    """从「项目输入」的结构化 brief 生成 Design Spec 草案，供规格确认页人工冻结。

    保留 brief 的 REQ-x / AC-x 编号以便需求追踪；配置了 LLM_API_KEY 时由架构
    Agent 润色规格说明，否则使用本地规则草案，两种模式都可走完整确认流程。
    """
    if not isinstance(brief, dict):
        raise ValueError("缺少项目 brief")
    title = str(brief.get("project_name") or "").strip()
    reqs = brief.get("requirements")
    if not title or not isinstance(reqs, list) or not 1 <= len(reqs) <= 30:
        raise ValueError("项目 brief 需包含名称和 1–30 条需求")
    clean = []
    for item in reqs:
        if not isinstance(item, dict):
            raise ValueError("需求格式无效")
        rid = str(item.get("requirement_id") or "").strip()
        rtitle = str(item.get("title") or "").strip()
        aid = str(item.get("acceptance_id") or "").strip()
        ac = str(item.get("acceptance_criteria") or "").strip()
        if not rid or not rtitle or not aid or not ac:
            raise ValueError("需求缺少编号、名称或验收条件")
        clean.append({"requirement_id": rid, "title": rtitle,
                      "acceptance_id": aid, "acceptance_criteria": ac})
    result = build_spec({
        "title": title,
        "requirements": [row["title"] for row in clean],
        "criteria": [row["acceptance_criteria"] for row in clean],
    })
    spec = result["spec"]
    brief_id = str(brief.get("brief_id") or "")
    old_req = {f"FR-{i}": row["requirement_id"] for i, row in enumerate(clean, 1)}
    old_ac = {f"AC-{i}": row["acceptance_id"] for i, row in enumerate(clean, 1)}
    remap_req = lambda values: [old_req[v] for v in values if v in old_req]
    remap_ac = lambda values: [old_ac[v] for v in values if v in old_ac]
    for gen, src in zip(spec["requirements"], clean):
        gen["requirement_id"] = src["requirement_id"]
        gen["acceptance_ids"] = [src["acceptance_id"]]
        gen["description"] = src["acceptance_criteria"]
        gen["source_refs"] = [brief_id]
    for stage in spec["stages"]:
        stage["requirement_ids"] = remap_req(stage.get("requirement_ids", []))
        stage["acceptance_ids"] = remap_ac(stage.get("acceptance_ids", []))
        stage["source_refs"] = [brief_id]
    goals = str(brief.get("goal") or "").strip()
    constraints = str(brief.get("constraints") or "").strip()
    users = str(brief.get("target_users") or "").strip()
    local_summary = (f"「{title}」共 {len(clean)} 项需求，覆盖 " +
                     "、".join(row["title"] for row in clean) + "。"
                     + (f"目标是{goals}。" if goals else "")
                     + (f"面向{users}。" if users else "")
                     + (f"边界与约束：{constraints}。" if constraints else ""))
    # 待澄清问题的逐项确认结论，原样写入 Spec 便于追溯（不依赖模型是否可用）
    clarifications = brief.get("clarifications")
    if isinstance(clarifications, list):
        clarifications = [str(c).strip() for c in clarifications if str(c).strip()][:32]
    else:
        clarifications = []
    spec["context"].update({
        "brief_id": brief_id,
        "project_goal": goals,
        "target_users": users,
        "template_id": str(brief.get("template_id") or ""),
        "template_version": str(brief.get("template_version") or ""),
        "spec_mode": "local",
        "spec_summary": local_summary[:1200],
        "clarifications": clarifications,
    })
    config = AIConfig.from_env()
    if config.api_key:
        try:
            client = AIClient(config=config)
            _, data = client.call_json(
                "architect",
                encode({"project": title, "goal": brief.get("goal", ""),
                        "constraints": brief.get("constraints", ""),
                        "requirements": clean}),
                system=("你是软件架构师。基于给定需求生成可确认的 Design Spec 说明。只输出 JSON 对象："
                        "{\"spec_summary\":\"一段 80–200 字的需求整体总结：这组需求共同要做出什么、覆盖哪些能力、"
                        "面向谁、有哪些边界与约束。要归纳成连贯的一段，不要逐条罗列，不要引入需求之外的新功能\","
                        "\"design_summary\":\"一段 60–160 字的架构与边界说明\","
                        "\"notes\":[\"每条需求一条 30–100 字实现要点，顺序与输入需求一致\"]}。"
                        "不要编造未给出的需求，不要输出其他字段。"),
                timeout_s=45,
            )
            overview = str(data.get("spec_summary") or "").strip()
            summary = str(data.get("design_summary") or "").strip()
            notes = data.get("notes")
            if overview:
                spec["context"]["spec_summary"] = overview[:1200]
            if summary:
                spec["context"]["ai_design_summary"] = summary[:600]
            if isinstance(notes, list) and len(notes) == len(clean):
                for gen, note in zip(spec["requirements"], notes):
                    text = str(note).strip()
                    if text:
                        gen["description"] = text[:500]
            spec["context"]["spec_mode"] = "model"
        except Exception:
            spec["context"].pop("ai_design_summary", None)
    return {"spec": spec, "design": result["design"], "mode": spec["context"]["spec_mode"]}


def preview(graph):
    order = validate_graph(graph)
    for task in graph["tasks"]:
        if "position" in task:
            position = task["position"]
            if not isinstance(position, dict) or set(position) != {"x", "y"} or any(
                type(value) is not int or not 0 <= value <= 40000 for value in position.values()
            ):
                raise ValueError("节点坐标必须是 0–40000 范围内的整数 x 和 y")
    if graph.get("implementation"):
        build_node(graph)
    by_id = {task["task_id"]: task for task in graph["tasks"]}
    waves = []
    remaining = order.copy()
    settled = set()
    while remaining:
        wave = [key for key in remaining if set(by_id[key]["dependencies"]) <= settled]
        waves.append(wave)
        settled.update(wave)
        remaining = [key for key in remaining if key not in settled]
    return {"order": order, "waves": waves}


PALETTE = {
    "architect": ("软件设计", "设计说明"),
    "developer": ("开发任务", "实现记录"),
    "tester": ("验收检查", "检查报告"),
    "reviewer": ("人工评审", "审批结论"),
    "observer": ("运行观察", "观测记录"),
}


def append_task(body):
    source = body.get("graph")
    preview(source)
    role = body.get("role")
    if not isinstance(role, str) or role not in PALETTE:
        raise ValueError("请选择节点库中的角色")
    graph = deepcopy(source)
    task_id = "T-M-" + uuid4().hex[:8]
    title, deliverable = PALETTE[role]
    dependencies, requirement_ids, acceptance_ids = [], [], []
    if role == "tester":
        dependencies = [task["task_id"] for task in graph["tasks"] if task["role"] == "developer"]
        requirements = parse_confirmed_spec(graph["spec"]).requirements
        requirement_ids = [item.requirement_id for item in requirements]
        acceptance_ids = list(dict.fromkeys(ac for item in requirements for ac in item.acceptance_ids))
    elif role in {"reviewer", "observer"}:
        prerequisites = {dep for task in graph["tasks"] for dep in task["dependencies"]}
        dependencies = [task["task_id"] for task in graph["tasks"] if task["task_id"] not in prerequisites]
    refs = ["manual:canvas"]
    metadata = {"requirement_ids": requirement_ids, "acceptance_ids": acceptance_ids,
                "test_ids": [f"TEST-{task_id}"] if role == "tester" else [], "source_refs": refs}
    task = {"task_id": task_id, "title": title, "role": role, "deliverable": deliverable, "priority": 100,
            "status": "PLANNED", "dependencies": dependencies, "human_gate": role == "reviewer",
            "planning": metadata}
    if body.get("position") is not None:
        task["position"] = body["position"]
    graph["tasks"].append(task)
    if not any(row["wbs_id"] == "WBS-MANUAL" for row in graph["wbs"]):
        graph["wbs"].append({"wbs_id": "WBS-MANUAL", "level": 1, "node_type": "PHASE",
                             "title": "画布新增任务", "owner_role": "pm", "deliverable": "", "task_id": ""})
    graph["wbs"].append({"wbs_id": "WBS-" + task_id, "level": 2, "node_type": "TASK",
                         "parent_id": "WBS-MANUAL",
                         "task_id": task_id, "title": title, "owner_role": role, "deliverable": deliverable,
                         **metadata})
    for row in graph["trace"]:
        if row["requirement_id"] in requirement_ids:
            row["task_ids"].append(task_id)
            row["test_ids"].extend(metadata["test_ids"])
    return {"graph": graph, "preview": preview(graph), "task_id": task_id}


def plan_for(body):
    raw = body.get("spec")
    if not isinstance(raw, dict):
        raise ValueError("需要 Design Spec JSON 对象")
    spec = parse_confirmed_spec(raw)
    if not spec.requirements or not spec.stages:
        raise ValueError("Design Spec 必须包含 requirements 和 stages")
    declared = {stage.stage_id for stage in spec.stages}
    for stage in spec.stages:
        if set(stage.depends_on) - declared:
            raise ValueError(f"{stage.stage_id} 引用了未知设计阶段")
    mode = body.get("mode", "local")
    if mode not in {"local", "model"}:
        raise ValueError("未知 PM 规划模式")
    gateway = ModelGateway(api_key="")
    if mode == "model":
        config = AIConfig.from_env()
        if not config.api_key:
            raise ValueError("请配置 LLM_API_KEY 后再使用模型规划")
        gateway = ModelGateway(api_key=config.api_key, base_url=config.base_url,
                               model=config.model, timeout_s=min(60, max(1, int(config.timeout_s))))
    case = next((key for key in CASES if encode(raw) == encode(spec_for(key))), None)
    implementation = definition(raw, case)
    executable_spec = parse_confirmed_spec(planning_spec(raw, implementation))
    result = ProductWorkflowService(gateway=gateway).plan(_prd(spec), executable_spec).to_dict()
    decomposition = result["decomposition"]
    tasks = decomposition["tasks"]
    for task in tasks:
        task["human_gate"] = task["role"] == "reviewer"
    graph = {"graph_id": f"G-{spec.spec_id}", "name": spec.title, "studio": "final",
             "spec": raw, "tasks": tasks, "wbs": result["wbs"], "trace": result["traceability"],
             "planning_mode": mode, "case": case, "implementation": implementation}
    if implementation:
        implementation["build_node"] = build_node(graph)
    return {"graph": graph, "preview": preview(graph)}


def _run_summary(run):
    attempts = sorted(
        ((node_id, attempt) for node_id, node in run["nodes"].items()
         for attempt in node["attempts"]),
        key=lambda item: item[1]["started_at"],
    )
    failures = [(position, node_id, attempt) for position, (node_id, attempt) in enumerate(attempts, 1)
                if attempt["status"] == "FAILED"]
    first_failure = None
    if failures:
        position, node_id, attempt = failures[0]
        first_failure = {"position": position, "node_id": node_id, "attempt": attempt["number"],
                         "evidence": attempt["artifact"]["id"],
                         "checks": [check for check in attempt["artifact"]["checks"] if not check["passed"]]}
    return {
        "id": run["id"], "revision": run["revision"], "status": run["status"], "digest": run["digest"],
        "initial_fixture": run.get("initial_fixture", attempts[0][1]["inputs"]["fixture"] if attempts else run["fixture"]),
        "final_fixture": run["fixture"], "first_failure": first_failure,
        "attempts": len(attempts), "failed_attempts": len(failures),
        "passed_nodes": sum(node["status"] == "PASSED" for node in run["nodes"].values()),
    }


def _changes(before, after, items, identifier, fields):
    old_items = {item[identifier]: item for item in before[items]}
    new_items = {item[identifier]: item for item in after[items]}
    changes = []
    for item_id in dict.fromkeys((*old_items, *new_items)):
        old, new = old_items.get(item_id), new_items.get(item_id)
        if old is None or new is None:
            changes.append({"id": item_id, "kind": "added" if old is None else "removed",
                            "title": (new if old is None else old)["title"], "fields": []})
            continue
        modified = [{"field": field, "before": old.get(field), "after": new.get(field)}
                    for field in fields if old.get(field) != new.get(field)]
        if modified:
            changes.append({"id": item_id, "kind": "modified", "title": new["title"], "fields": modified})
    return changes


class FinalWorkflow:
    def __init__(self, versions: WorkflowTrials):
        self.versions = versions
        self._worker_lock = Lock()
        self._active_workers = set()
        with self.versions.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS final_runs (
                id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES workflow_versions(id),
                status TEXT NOT NULL, updated_at TEXT NOT NULL, record TEXT NOT NULL)""")
            self._recover(db)

    def _recover(self, db):
        for row in db.execute("SELECT record FROM final_runs WHERE status='RUNNING'").fetchall():
            run = json.loads(row["record"])
            run["status"] = "PAUSED"
            self.versions.event(run, "RECOVERED", message="服务重启，运行已暂停，可按原版本继续")
            self._save(db, run)

    def freeze(self, graph):
        if not isinstance(graph, dict) or graph.get("studio") != "final":
            raise ValueError("请先生成 PM 计划")
        if any(type(task.get("human_gate")) is not bool for task in graph.get("tasks", ())
               if isinstance(task, dict)):
            raise ValueError("审批设置必须为 true 或 false")
        raw = graph.get("spec")
        if not isinstance(raw, dict):
            raise ValueError("缺少 Design Spec")
        spec = parse_confirmed_spec(raw)
        if graph.get("graph_id") != f"G-{spec.spec_id}":
            raise ValueError("工作流编号与规格不一致")
        graph = deepcopy(graph)
        graph["case"] = next((case for case in CASES if encode(raw) == encode(spec_for(case))), None)
        implementation = definition(raw, graph["case"])
        graph["implementation"] = implementation
        preview(graph)
        if implementation:
            implementation["build_node"] = build_node(graph)
            implementation["files"] = files_for(implementation)
        version = self.versions.freeze(graph)
        return {"id": version["id"], "revision": version["revision"], "digest": version["digest"]}

    def list(self):
        with self.versions.transaction(write=False) as db:
            return [
                {"id": row["id"], "name": record["name"], "status": row["status"],
                 "updated_at": row["updated_at"], "revision": record["revision"],
                 "graph_id": record["graph"]["graph_id"], "has_delivery": bool(record.get("product"))}
                for row in db.execute("SELECT * FROM final_runs ORDER BY updated_at DESC LIMIT 100")
                for record in [json.loads(row["record"])]
            ]

    @staticmethod
    def _read(db, run_id):
        row = db.execute("SELECT record FROM final_runs WHERE id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError("运行不存在")
        return json.loads(row["record"])

    def get(self, run_id):
        with self.versions.transaction(write=False) as db:
            return self._read(db, run_id)

    def delivery(self, run_id):
        run = self.get(run_id)
        if run["status"] != "COMPLETED" or not run.get("product"):
            raise ValueError("运行通过验收并完成后可下载交付包")
        return archive_for(run)

    def compare(self, baseline_id, candidate_id):
        if not baseline_id or not candidate_id or baseline_id == candidate_id:
            raise ValueError("请选择两次不同的运行")
        with self.versions.transaction(write=False) as db:
            before = self._read(db, baseline_id)
            after = self._read(db, candidate_id)
        old_graph, new_graph = before["graph"], after["graph"]
        if old_graph["graph_id"] != new_graph["graph_id"]:
            raise ValueError("请选择同一工作流的两次运行")
        baseline, candidate = _run_summary(before), _run_summary(after)
        task_changes = _changes(old_graph, new_graph, "tasks", "task_id",
                                ("title", "role", "dependencies", "human_gate", "deliverable", "priority"))
        old_spec = parse_confirmed_spec(old_graph["spec"]).to_dict()
        new_spec = parse_confirmed_spec(new_graph["spec"]).to_dict()
        requirement_changes = _changes(old_spec, new_spec, "requirements", "requirement_id",
                                       ("title", "description", "acceptance_ids"))
        same_fixture = baseline["initial_fixture"] == candidate["initial_fixture"]
        old_failure, new_failure = baseline["first_failure"], candidate["first_failure"]
        same_failure = old_failure and new_failure and bool(old_failure["checks"]) and (
            old_graph.get("case"), old_failure["node_id"], old_failure["checks"]
        ) == (new_graph.get("case"), new_failure["node_id"], new_failure["checks"])
        earlier = None
        if same_fixture and same_failure and not requirement_changes:
            earlier = old_failure["position"] - new_failure["position"]
        return {"baseline": baseline, "candidate": candidate, "same_input": same_fixture,
                "failure_attempts_earlier": earlier, "tasks": task_changes, "requirements": requirement_changes}

    @staticmethod
    def _save(db, run):
        db.execute("UPDATE final_runs SET status=?, updated_at=?, record=? WHERE id=?",
                   (run["status"], now(), encode(run), run["id"]))

    def create(self, version_id, fixture):
        if not isinstance(version_id, str) or fixture not in ("normal", "draft-visible", "code-defect", "review-mixed"):
            raise ValueError("需要有效版本与测试输入")
        with self.versions.transaction() as db:
            version = self.versions.version(db.execute("SELECT * FROM workflow_versions WHERE id=?",
                                                       (version_id,)).fetchone())
            graph = version["snapshot"]
            if graph.get("studio") != "final":
                raise ValueError("请选择正式工作台生成的版本")
            if fixture == "draft-visible" and graph.get("case") != "community":
                raise ValueError("草稿误公开输入仅供内容社区案例使用")
            if fixture == "code-defect" and (graph.get("implementation") or {}).get("kind") != "contract":
                raise ValueError("源码故障演示仅适用于已确认工程契约的项目")
            review_id = self._review_gate(graph) if fixture in {"normal", "review-mixed"} else None
            if fixture == "review-mixed" and not review_id:
                raise ValueError("混合缺陷演示需要预算账本及位于测试之后的人工 REVIEW 节点")
            run = {"id": "RUN-" + uuid4().hex[:16], "version_id": version_id, "name": graph["name"],
                   "revision": version["revision"], "digest": version["digest"], "created_at": now(),
                   "status": "RUNNING", "initial_fixture": fixture, "fixture": fixture, "graph": graph, "events": [],
                   "nodes": {task["task_id"]: {"status": "PENDING", "attempts": []} for task in graph["tasks"]}}
            if review_id:
                run["scoped_review"] = review_id
            self.versions.event(run, "RUN_STARTED", operator="工作台")
            db.execute("INSERT INTO final_runs VALUES (?, ?, ?, ?, ?)",
                       (run["id"], version_id, run["status"], now(), encode(run)))
        self._worker(run["id"])
        return run

    @staticmethod
    def _review_gate(graph):
        implementation = graph.get("implementation") or {}
        if (implementation.get("contract") or {}).get("profile") != "ledger":
            return None
        tasks = {task["task_id"]: task for task in graph["tasks"]}
        review = [key for key, task in tasks.items() if task["role"] == "reviewer" and task["human_gate"] and
                  task.get("planning", {}).get("source_stage_id") == "S-REVIEW"]
        if len(review) != 1:
            return None
        ancestors = set()
        queue = list(tasks[review[0]]["dependencies"])
        while queue:
            key = queue.pop()
            if key not in ancestors:
                ancestors.add(key)
                queue.extend(tasks[key]["dependencies"])
        required = {key for key, task in tasks.items() if task["role"] == "tester"}
        return review[0] if required <= ancestors and implementation["build_node"] in ancestors else None

    def _worker(self, run_id):
        with self._worker_lock:
            if run_id in self._active_workers:
                return
            self._active_workers.add(run_id)
            Thread(target=self._dispatch, args=(run_id,), daemon=True).start()

    def _dispatch(self, run_id):
        try:
            while True:
                sleep(0.25)
                run = self.get(run_id)
                if run["status"] != "RUNNING":
                    break
                sequence = len(run["events"])
                self._advance(run)
                with self.versions.transaction() as db:
                    current = self._read(db, run_id)
                    if current["status"] == "RUNNING" and len(current["events"]) == sequence:
                        self._save(db, run)
        finally:
            with self._worker_lock:
                self._active_workers.discard(run_id)
        if self.get(run_id)["status"] == "RUNNING":
            self._worker(run_id)

    def _advance(self, run):
        graph, nodes = run["graph"], run["nodes"]
        tasks = {task["task_id"]: task for task in graph["tasks"]}
        ready = next((tasks[key] for key in preview(graph)["order"] if nodes[key]["status"] == "PENDING"
                      and all(nodes[dep]["status"] == "PASSED" for dep in tasks[key]["dependencies"])), None)
        if ready is None:
            run["status"] = "COMPLETED" if all(node["status"] == "PASSED" for node in nodes.values()) else "BLOCKED"
            self.versions.event(run, "RUN_FINISHED", state=run["status"])
            return
        key = ready["task_id"]
        node = nodes[key]
        number = len(node["attempts"]) + 1
        started = now()
        self.versions.event(run, "NODE_STARTED", key, attempt=number)
        checks = []
        implementation = graph.get("implementation")
        product_hashes = None
        development = None
        stage = ready.get("planning", {}).get("source_stage_id")
        mixed = run["fixture"] == "review-mixed"
        review_gate = key == run.get("scoped_review")
        if implementation and (implementation.get("contract") or {}).get("profile") == "ledger" and stage in {
            "S-LEDGER-DATA", "S-LEDGER-API"
        }:
            checks = check_ledger_artifact(implementation["files"], stage)
        elif implementation and key == implementation["build_node"]:
            try:
                if implementation["kind"] == "contract":
                    files, development = develop_contract(run, ready, number, implementation)
                    if mixed:
                        files = inject_mixed(files)
                else:
                    files = implementation["files"]
                product_hashes = digest_files(files)
                run["product"] = {"files": files, "sha256": product_hashes, "build_node": key}
            except (SandboxError, OSError, ValueError) as exc:
                checks = [{"acceptance_id": "P4-BUILD", "name": "生成工作区产物",
                           "expected": "可执行文件", "actual": type(exc).__name__, "passed": False}]
        elif implementation and ready["role"] == "tester":
            product_hashes = run["product"]["sha256"]
            names = CASES[graph["case"]][1] if graph.get("case") else ()
            checks = verify_product(run["product"]["files"], run["fixture"], names)
        elif review_gate:
            product_hashes = run["product"]["sha256"]
            checks = checks_for(run["product"]["files"])
        elif ready["role"] == "tester" and graph.get("case"):
            checks = acceptance(graph["case"], run["fixture"] == "draft-visible")
        inputs = {"fixture": run["fixture"], "requirements": ready.get("planning", {}).get("requirement_ids", []),
                  "upstream": [nodes[dep]["attempts"][-1]["artifact"]["id"] for dep in ready["dependencies"]]}
        if run.get("active_rework") and key in run["active_rework"]["affected"]:
            inputs["rework"] = {field: run["active_rework"][field] for field in ("id", "reason", "steps", "evidence")}
        if ready["role"] == "tester" and not graph.get("case") and not implementation:
            covered = set()
            pending = list(ready["dependencies"])
            visited = set()
            while pending:
                dependency = pending.pop()
                if dependency in visited:
                    continue
                visited.add(dependency)
                covered.update(nodes[dependency]["attempts"][-1]["inputs"]["requirements"])
                pending.extend(tasks[dependency]["dependencies"])
            required = set(inputs["requirements"])
            checks = [{"acceptance_id": "COVERAGE", "name": "上游工件包含所需需求编号",
                       "input": inputs["upstream"], "actual": sorted(covered), "expected": sorted(required),
                       "passed": bool(required) and required <= covered}]
        artifact_body = {"title": ready["deliverable"], "task": ready["title"], "role": ready["role"],
                         "criteria": ready.get("planning", {}).get("acceptance_criteria", []),
                         "inputs": inputs, "checks": checks}
        if product_hashes:
            artifact_body["product_sha256"] = product_hashes
        if development:
            artifact_body["development"] = development
        digest = sha256(encode(artifact_body).encode()).hexdigest()
        passed = all(check["passed"] for check in checks)
        node["status"] = ("WAITING_APPROVAL" if ready["human_gate"] else "PASSED") if passed else "FAILED"
        if run.get("scoped_review") and ready["role"] == "tester" and not ready["human_gate"] and checks and (
            all(check["acceptance_id"] != "BUILD-EXEC" for check in checks)
        ):
            # QA supplies findings to the designated gate after executing the suite.
            node["status"] = "PASSED"
        if review_gate:
            node["status"] = "WAITING_APPROVAL"
        node["attempts"].append({"number": number, "started_at": started, "finished_at": now(),
                                 "status": "PASSED" if passed else "FAILED", "inputs": inputs,
                                 "artifact": {"id": f"{run['id']}/{key}/{number}", "sha256": digest, **artifact_body}})
        self.versions.event(run, "NODE_FINISHED", key, attempt=number, state=node["status"],
                            evidence=node["attempts"][-1]["artifact"]["id"])
        if review_gate:
            issues = collect(checks, node["attempts"][-1]["artifact"]["id"])
            run["review_issues"] = issues
            run["review_verification"] = {"sha256": product_hashes, "checks": checks}
            for issue in issues:
                self.versions.event(run, "DEFECT_OPENED", key, defect=issue["id"], comment=issue["title"])
        if node["status"] in {"WAITING_APPROVAL", "FAILED"}:
            run["status"] = node["status"]
            self.versions.event(run, "RUN_WAITING", key, state=run["status"])

    def action(self, run_id, body):
        action = body.get("action")
        operator = body.get("operator", "答辩操作员")
        if not isinstance(operator, str) or not operator.strip() or len(operator) > 80:
            raise ValueError("请输入有效的操作人")
        comment = body.get("comment", "")
        if not isinstance(comment, str) or len(comment) > 500:
            raise ValueError("备注最多 500 字")
        targets = {"pause": "RUNNING", "resume": "PAUSED", "retry": "FAILED",
                   "approve": "WAITING_APPROVAL", "reject": "WAITING_APPROVAL"}
        if not isinstance(action, str) or action not in targets:
            raise ValueError("未知运行操作")
        with self.versions.transaction() as db:
            run = self._read(db, run_id)
            if run["status"] != targets[action]:
                raise ValueError("运行状态已改变，请刷新后重试")
            if action in {"approve", "reject"} and not comment.strip():
                raise ValueError("请填写审批或退回意见")
            if action == "approve" and (
                any(issue["status"] != "CLOSED" for issue in run.get("review_issues", []))
                or not all(check["passed"] for check in run.get("review_verification", {}).get("checks", []))
            ):
                raise ValueError("逐条核销评审缺陷并通过回归后，才能签收")
            if action == "reject" and run.get("review_issues"):
                raise ValueError("本次评审已登记缺陷，请按缺陷单处理")
            node_id = None
            evidence = None
            if action in {"retry", "approve", "reject"}:
                node_id, node = next((key, node) for key, node in run["nodes"].items()
                                     if node["status"] == targets[action])
                evidence = node["attempts"][-1]["artifact"]["id"]
                node["status"] = {"retry": "PENDING", "approve": "PASSED", "reject": "RETURNED"}[action]
                if action == "reject":
                    run["return_note"] = {"node_id": node_id, "reason": comment.strip(), "evidence": evidence}
                if action == "retry" and body.get("correct_fixture") is True:
                    run["fixture"] = "normal"
            run["status"] = {"pause": "PAUSED", "reject": "RETURNED"}.get(action, "RUNNING")
            run.pop("rework_proposal", None)
            self.versions.event(run, action.upper(), node_id, operator=operator.strip(), comment=comment.strip(),
                                state=run["status"], evidence=evidence)
            self._save(db, run)
        if run["status"] == "RUNNING":
            self._worker(run_id)
        return run

    def review_issue(self, run_id, body):
        action, operator = body.get("action"), body.get("operator")
        note = body.get("note", "")
        if not isinstance(operator, str) or not 1 <= len(operator.strip()) <= 80:
            raise ValueError("请填写处理人")
        if not isinstance(note, str) or len(note.strip()) > 500:
            raise ValueError("说明最多 500 字")
        operator, note = operator.strip(), note.strip()
        run = self.get(run_id)
        review = next((key for key, node in run["nodes"].items() if node["status"] == "WAITING_APPROVAL"), None)
        if run["status"] != "WAITING_APPROVAL" or review is None:
            raise ValueError("缺陷单只能在人工评审阶段处理")
        sequence = len(run["events"])
        issues = run.setdefault("review_issues", [])
        if action == "add":
            title, owner = body.get("title"), body.get("owner")
            if not note or not all(isinstance(value, str) and 1 <= len(value.strip()) <= 100 for value in (title, owner)):
                raise ValueError("请填写缺陷标题、负责人和复现证据")
            issue = finding("human", title=title.strip(), category="manual", owner=owner.strip(), evidence=note)
            issues.append(issue)
            event = "DEFECT_OPENED"
        else:
            issue = next((item for item in issues if item["id"] == body.get("id")), None)
            if not issue:
                raise KeyError("缺陷不存在")
            event = self._update_issue(run, issue, action, note, operator)
        with self.versions.transaction() as db:
            current = self._read(db, run_id)
            if current["status"] != run["status"] or len(current["events"]) != sequence:
                raise ValueError("评审已发生变更，请刷新后重试")
            self.versions.event(run, event, review, defect=issue["id"], operator=operator, comment=note or issue["title"])
            self._save(db, run)
        return run

    @staticmethod
    def _update_issue(run, issue, action, note, operator):
        if action == "analyze" and issue["status"] == "OPEN":
            config = AIConfig.from_env()
            if not config.api_key:
                raise ValueError("请先在模型页配置在线模型")
            evidence = issue.get("evidence", "")
            if isinstance(evidence, dict):
                result = evidence.get("result") or {}
                evidence = {name: json.dumps(result.get(name), ensure_ascii=False)[:280]
                            for name in ("input", "expected", "actual")}
            try:
                call, advice = AIClient(config=config).call_json(
                    "tester", encode({"title": issue["title"], "file": issue["file"], "check": issue["check"],
                                      "evidence": evidence, "feedback": note}),
                    system='你在分析一条软件缺陷。只返回 JSON {"diagnosis":"根因或待验证假设",'
                           '"verification":"应如何复验这条缺陷"}。只根据给定材料提供建议，不执行操作。',
                    timeout_s=25,
                )
            except SandboxError as exc:
                raise ValueError("本项 AI 分析失败，请检查模型连接") from exc
            fields = ("diagnosis", "verification")
            if not isinstance(advice, dict) or any(
                not isinstance(advice.get(name), str) or not advice[name].strip() for name in fields
            ):
                raise ValueError("模型未返回本项缺陷的根因和复验建议")
            issue["advice"] = {"call_id": call.call_id, **{name: advice[name].strip()[:350] for name in fields}}
            return "DEFECT_ANALYZED"
        if action == "repair" and issue["origin"] == "machine" and issue["status"] == "OPEN" and issue["file"]:
            previous = run["product"]
            files, hashes, patch = scoped_fix(previous["files"], issue)
            checks = checks_for(files)
            result = next(row for row in checks if row["acceptance_id"] == issue["check"])
            if not patch or not result["passed"]:
                raise ValueError("本次修补没有通过该缺陷的验收")
            run["product"] = {**previous, "files": files, "sha256": hashes}
            run["review_verification"] = {"sha256": hashes, "checks": checks}
            issue.update(status="READY", repair={"patch": patch, "before": previous["sha256"][issue["file"]],
                                                "after": hashes[issue["file"]], "result": result, "operator": operator})
            return "DEFECT_REPAIRED"
        if action == "submit" and issue["origin"] == "human" and issue["status"] == "OPEN" and note:
            issue.update(status="READY", repair={"evidence": note, "operator": operator})
            return "DEFECT_REPAIRED"
        if action == "close" and issue["status"] == "READY" and note:
            if issue["origin"] == "machine":
                verified = run["review_verification"]
                if verified["sha256"] != run["product"]["sha256"] or not any(
                    row["acceptance_id"] == issue["check"] and row["passed"] for row in verified["checks"]
                ):
                    raise ValueError("当前产物缺少该缺陷的有效复验")
            issue.update(status="CLOSED", decision={"operator": operator, "note": note, "at": now()})
            return "DEFECT_CLOSED"
        if action == "reopen" and issue["origin"] == "human" and issue["status"] == "READY" and note:
            issue.update(status="OPEN")
            issue.setdefault("rejected_evidence", []).append({**issue.pop("repair"), "reason": note})
            return "DEFECT_REOPENED"
        raise ValueError("缺陷状态与操作不匹配，或缺少核销说明")

    def rework(self, run_id, body):
        run = self.get(run_id)
        if run["status"] not in {"FAILED", "RETURNED"}:
            raise ValueError("只有失败或已退回的运行可以分析返工")
        node_id = next(key for key, node in run["nodes"].items() if node["status"] == run["status"])
        tasks = {task["task_id"]: task for task in run["graph"]["tasks"]}
        candidates = {node_id}
        for key in reversed(preview(run["graph"])["order"]):
            if key in candidates:
                candidates.update(tasks[key]["dependencies"])
        targets = [{"id": key, "title": tasks[key]["title"], "role": tasks[key]["role"]}
                   for key in tasks if key in candidates]
        evidence = []
        for key in [node_id, *(item["id"] for item in reversed(targets) if item["id"] != node_id)]:
            attempts = run["nodes"][key]["attempts"]
            if attempts:
                artifact = attempts[-1]["artifact"]
                evidence.append({"node_id": key, "id": artifact["id"], "checks": artifact["checks"][:6],
                                 "criteria": artifact["criteria"][:6]})
        evidence = evidence[:12]
        feedback = body.get("comment", "")
        if not isinstance(feedback, str) or len(feedback) > 500:
            raise ValueError("返工说明最多 500 字")
        reason = feedback.strip() or run.get("return_note", {}).get("reason") or "检查当前节点的验收失败"
        mode = body.get("mode", "local")
        if mode not in ("local", "model"):
            raise ValueError("未知返工分析模式")
        target = next((item["id"] for item in reversed(targets) if item["role"] == "developer"), node_id)
        implementation = run["graph"].get("implementation") or {}
        if implementation.get("kind") == "contract" and implementation["build_node"] in candidates:
            target = implementation["build_node"]
        diagnosis = "审核意见需回到相关上游节点处理。" if run["status"] == "RETURNED" else "当前验收结果与预期不一致。"
        steps = ["核对退回意见和验收证据", "重跑所选节点及其下游验收"]
        if mode == "model":
            config = AIConfig.from_env()
            if not config.api_key:
                raise ValueError("未配置在线模型")
            try:
                _, result = AIClient(config=config).call_json("tester", encode({
                    "goal": run["name"], "failed_node": node_id, "feedback": reason,
                    "candidates": targets, "evidence": evidence,
                }), system="根据提供的工程证据分析返工。只能推荐候选节点。只返回 JSON："
                           "{target_id:节点ID, diagnosis:根因或待验证假设, steps:[最多5条具体返工步骤]}。",
                    timeout_s=25)
            except SandboxError as exc:
                raise ValueError("AI 返工分析失败，请检查配置或改用本地规则") from exc
            target, diagnosis, steps = result.get("target_id"), result.get("diagnosis"), result.get("steps")
            if not isinstance(target, str) or target not in candidates or not isinstance(diagnosis, str) or not (
                isinstance(steps, list) and 1 <= len(steps) <= 5 and all(isinstance(step, str) and step.strip() for step in steps)
            ):
                raise ValueError("模型建议的节点或返工步骤不符合当前运行")
            diagnosis, steps = diagnosis[:500], [step[:250] for step in steps]
        proposal = {"id": "RW-" + uuid4().hex[:12], "mode": mode, "target": target,
                    "source_node": node_id, "reason": reason, "diagnosis": diagnosis, "steps": steps,
                    "candidates": targets, "evidence": [item["id"] for item in evidence],
                    "failed_checks": [check for item in evidence for check in item["checks"] if not check["passed"]][:8]}
        with self.versions.transaction() as db:
            current = self._read(db, run_id)
            if current["status"] != run["status"] or len(current["events"]) != len(run["events"]):
                raise ValueError("运行已发生变化，请重新分析")
            current["rework_proposal"] = proposal
            self.versions.event(current, "REWORK_PROPOSED", node_id, proposal=proposal)
            self._save(db, current)
        return current

    def rollback(self, run_id, body):
        operator = body.get("operator")
        if not isinstance(operator, str) or not operator.strip() or len(operator.strip()) > 80:
            raise ValueError("请填写回退确认人")
        with self.versions.transaction() as db:
            run = self._read(db, run_id)
            proposal = run.get("rework_proposal")
            if run["status"] not in {"FAILED", "RETURNED"} or not proposal or proposal["id"] != body.get("proposal_id"):
                raise ValueError("返工方案已失效，请重新分析")
            target = body.get("target")
            if target not in [item["id"] for item in proposal["candidates"]]:
                raise ValueError("回退点必须是当前节点或其上游")
            tasks = {task["task_id"]: task for task in run["graph"]["tasks"]}
            affected = {target}
            for key in preview(run["graph"])["order"]:
                if affected.intersection(tasks[key]["dependencies"]):
                    affected.add(key)
            for key in affected:
                run["nodes"][key]["status"] = "PENDING"
            if run.get("product", {}).get("build_node") in affected:
                run["prior_product"] = run.pop("product")
            if body.get("correct_fixture") is True:
                run["fixture"] = "normal"
            run["active_rework"] = {**proposal, "target": target, "affected": sorted(affected)}
            run.pop("return_note", None)
            run.pop("rework_proposal", None)
            run["status"] = "RUNNING"
            self.versions.event(run, "ROLLBACK", target, operator=operator.strip(), state="RUNNING",
                                rework_id=proposal["id"], affected=sorted(affected), comment=proposal["reason"])
            self._save(db, run)
        self._worker(run_id)
        return run
