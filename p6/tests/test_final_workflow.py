"""Exercise the production HTTP handler and SQLite runtime without a network socket."""

from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from time import monotonic, sleep
from types import SimpleNamespace
from zipfile import ZipFile

from p6.api import make_handler
from p6.store import P6Store


def client(db_path):
    store = P6Store(db_path)
    handler = make_handler(store)

    class Connection:
        def __init__(self, raw):
            self.incoming = BytesIO(raw)
            self.outgoing = BytesIO()

        def makefile(self, mode, *args):
            return self.incoming

        def sendall(self, data):
            self.outgoing.write(data)

    def request(path, payload=None, status=200, content_type=None):
        body = b"" if payload is None else json.dumps(payload).encode()
        method = "GET" if payload is None else "POST"
        header = (f"{method} {path} HTTP/1.0\r\nHost: localhost\r\n"
                  f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n")
        connection = Connection(header.encode() + body)
        handler(connection, ("127.0.0.1", 10000), None)
        response, contents = connection.outgoing.getvalue().split(b"\r\n\r\n", 1)
        assert int(response.split()[1]) == status, contents
        if content_type is not None:
            assert content_type.encode() in response
        return json.loads(contents) if b"application/json" in response else contents

    return store, request


def wait_for(request, run_id, state):
    deadline = monotonic() + 8
    while monotonic() < deadline:
        run = request("/api/final/runs/" + run_id)
        if run["status"] == state:
            return run
        sleep(0.05)
    raise AssertionError(f"expected {state}, observed {run['status']}")


def test_case_workflows_persist_attempts_and_versions(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    db_path = tmp_path / "final.sqlite3"
    store, request = client(db_path)
    assert b"workbench" in request("/")
    assert b"renderCanvas" in request("/js/workflow-canvas.mjs", content_type="text/javascript")
    specs = {case["id"]: case["spec"] for case in request("/api/final/cases")["cases"]}
    reports = {}
    for key, spec in specs.items():
        plan = request("/api/final/plan", {"spec": spec})
        graph = plan["graph"]
        assert graph["wbs"] and graph["trace"]
        graph["tasks"][0]["position"] = {"x": 160, "y": 90}
        assert len(plan["preview"]["waves"][0]) == (2 if key == "chat" else 3)
        version = request("/api/final/freeze", {"graph": graph})
        assert request("/api/final/freeze", {"graph": graph}) == version
        run = request("/api/final/runs", {"version_id": version["id"],
                      "fixture": "draft-visible" if key == "community" else "normal"}, status=201)
        path = "/api/final/runs/" + run["id"] + "/action"
        delivery = "/api/final/runs/" + run["id"] + "/delivery"
        request(delivery, status=409)
        if key == "community":
            request(path, {"action": "pause"})
            paused = request("/api/final/runs/" + run["id"])
            sleep(0.35)
            assert request("/api/final/runs/" + run["id"]) == paused
            request(path, {"action": "resume"})
            failed = wait_for(request, run["id"], "FAILED")
            attempt = failed["nodes"]["T-04"]["attempts"][0]
            assert attempt["artifact"]["checks"][0]["actual"] == ["note", "draft"]
            request(path, {"action": "retry", "correct_fixture": True})
        wait_for(request, run["id"], "WAITING_APPROVAL")
        request(path, {"action": "approve", "operator": "验收员", "comment": "已复核证据"})
        completed = wait_for(request, run["id"], "COMPLETED")
        assert completed["graph"]["tasks"][0]["position"] == {"x": 160, "y": 90}
        with ZipFile(BytesIO(request(delivery))) as archive:
            assert archive.testzip() is None
            assert set(archive.namelist()) == {"app.py", "index.html", "README.md", "verification.json"}
            evidence = json.loads(archive.read("verification.json"))
            assert evidence["run_id"] == run["id"]
            assert evidence["sha256"]["app.py"] == sha256(archive.read("app.py")).hexdigest()
            assert all(check["passed"] for check in evidence["checks"][-1]["checks"])
        reports[key] = completed
        assert len(completed["events"]) >= len(completed["nodes"]) * 2
        assert any(event["type"] == "APPROVE" and event["operator"] == "验收员"
                   for event in completed["events"])
        if key == "community":
            assert [entry["status"] for entry in completed["nodes"]["T-04"]["attempts"]] == ["FAILED", "PASSED"]
            modified = deepcopy(graph)
            modified["tasks"][4]["human_gate"] = False
            assert request("/api/final/freeze", {"graph": modified})["revision"] == version["revision"] + 1
            modified["tasks"][0]["dependencies"] = ["T-05"]
            request("/api/final/preview", {"graph": modified}, status=422)
    store.close()
    reopened, reload = client(db_path)
    for report in reports.values():
        assert reload("/api/final/runs/" + report["id"]) == report
    reopened.close()


def test_custom_requirements_make_design_and_dispatch(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    store, request = client(tmp_path / "custom.sqlite3")
    draft = request("/api/final/intake", {"title": "二手书交换", "requirements": ["发布书目", "标记已交换"]})
    assert draft["design"]["status"] == "DRAFT"
    plan = request("/api/final/plan", {"spec": draft["spec"]})
    assert plan["graph"]["case"] is None
    graph = plan["graph"]
    graph["tasks"][-1]["human_gate"] = False
    inserted = request("/api/final/tasks", {"graph": graph, "role": "observer", "position": {"x": 340, "y": 125}})
    graph = inserted["graph"]
    task_id = inserted["task_id"]
    assert graph["wbs"][-1]["task_id"] == task_id
    assert graph["tasks"][-1]["dependencies"] == ["T-04"]
    version = request("/api/final/freeze", {"graph": graph})
    run = request("/api/final/runs", {"version_id": version["id"]}, status=201)
    complete = wait_for(request, run["id"], "COMPLETED")
    check = complete["nodes"]["T-03"]["attempts"][0]["artifact"]["checks"][0]
    assert check["passed"] and check["actual"] == ["FR-1", "FR-2"]
    assert complete["nodes"][task_id]["status"] == "PASSED"
    assert complete["graph"]["tasks"][-1]["position"] == {"x": 340, "y": 125}
    store.close()


def test_v7_entry_and_desktop_intake_join_the_same_workflow(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    feature = {"name": "预约会议室", "acceptance": "同一时段重复预约时提示冲突"}
    monkeypatch.setattr("p6.api.parse_brief", lambda text: {
        "raw": {"name": "会议预约", "features": [feature]}
    })
    store, request = client(tmp_path / "integrated.sqlite3")
    assert b'id="ideaForm"' in request("/")
    assert b'id="engineering-frame"' not in request("/index.html")
    request("/legacy", status=404)
    raw = request("/api/final/intake/parse", {"text": "让实验室成员预约会议室"})["raw"]
    draft = request("/api/final/intake", {
        "title": raw["name"], "requirements": [raw["features"][0]["name"]],
        "criteria": [raw["features"][0]["acceptance"]],
    })["spec"]
    assert draft["requirements"][0]["description"] == feature["acceptance"]
    assert draft["stages"][0]["acceptance_criteria"] == [feature["acceptance"]]
    plan = request("/api/final/plan", {"spec": draft})
    assert plan["graph"]["spec"]["requirements"][0]["description"] == feature["acceptance"]
    store.close()


def test_discussion_projects_keep_independent_draft_revisions(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    path = tmp_path / "projects.sqlite3"
    store, request = client(path)
    prefix = "/api/final/discussions"
    first = request(prefix, {"idea": "做一个校园聊天工具", "mode": "local"}, status=202)
    second = request(prefix, {"idea": "做一个分类预算账本", "mode": "local"}, status=202)
    for item in (first, second):
        wait_for(lambda _, key=item["id"]: request(prefix + "/" + key), item["id"], "AWAITING_APPROVAL")
    first_url = prefix + "/" + first["id"]
    second_url = prefix + "/" + second["id"]
    reviewed = request(first_url + "/approve", {"operator": "产品", "clarification": "保留会话历史"})
    spec = request(first_url + "/confirm-design", {"operator": "架构", "contract": reviewed["contract"]})["spec"]
    graph = request("/api/final/plan", {"spec": spec})["graph"]
    graph["tasks"][0]["position"] = {"x": 140, "y": 90}
    assert request(first_url + "/draft") == {"revision": 0, "draft": None}
    assert request(first_url + "/draft", {"graph": graph, "revision": 0})["revision"] == 1
    request(first_url + "/draft", {"graph": graph, "revision": 0}, 422)
    request(second_url + "/draft", {"graph": graph, "revision": 0}, 422)
    assert len(request(prefix)["projects"]) == 2
    store.close()
    reopened, request = client(path)
    assert request(first_url + "/draft")["draft"]["tasks"][0]["position"] == {"x": 140, "y": 90}
    assert request(second_url + "/draft")["draft"] is None
    reopened.close()


def test_review_gate_requires_each_human_finding_to_be_closed(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    store, request = client(tmp_path / "findings.sqlite3")
    draft = request("/api/final/intake", {"title": "预约", "requirements": ["提交预约"]})
    plan = request("/api/final/plan", {"spec": draft["spec"]})
    version = request("/api/final/freeze", {"graph": plan["graph"]})
    run = request("/api/final/runs", {"version_id": version["id"]}, status=201)
    wait_for(request, run["id"], "WAITING_APPROVAL")
    path = "/api/final/runs/" + run["id"]
    updated = request(path + "/review-issue", {
        "action": "add", "operator": "评审", "title": "冲突提示缺失", "owner": "前端",
        "note": "第二次提交相同时段时未显示状态",
    })
    issue = updated["review_issues"][0]
    received = {}

    def model_analysis(role, prompt, **kwargs):
        received.update(json.loads(prompt))
        return SimpleNamespace(call_id="review-scope"), {"diagnosis": "缺少冲突提示", "verification": "重复预约同一时段"}

    monkeypatch.setattr("p6.final_workflow.AIConfig.from_env", lambda: SimpleNamespace(api_key="test"))
    monkeypatch.setattr("p6.final_workflow.AIClient", lambda config: SimpleNamespace(call_json=model_analysis))
    analyzed = request(path + "/review-issue", {"id": issue["id"], "action": "analyze", "operator": "评审"})
    assert set(received) == {"title", "check", "file", "evidence", "feedback"}
    assert analyzed["review_issues"][0]["advice"]["call_id"] == "review-scope"
    assert analyzed["review_issues"][0]["status"] == "OPEN"
    approval = {"operator": "评审", "action": "approve", "comment": "签收"}
    request(path + "/action", approval, 422)
    request(path + "/review-issue", {"id": issue["id"], "action": "close", "operator": "评审", "note": "直接关"}, 422)
    request(path + "/review-issue", {"id": issue["id"], "action": "submit", "operator": "前端", "note": "记录一"})
    reopened = request(path + "/review-issue", {
        "id": issue["id"], "action": "reopen", "operator": "评审", "note": "缺少截图",
    })
    assert reopened["review_issues"][0]["rejected_evidence"][0]["evidence"] == "记录一"
    request(path + "/review-issue", {"id": issue["id"], "action": "submit", "operator": "前端", "note": "记录二及截图编号"})
    closed = request(path + "/review-issue", {
        "id": issue["id"], "action": "close", "operator": "评审", "note": "复验通过",
    })
    assert closed["review_issues"][0]["status"] == "CLOSED"
    request(path + "/action", approval)
    wait_for(request, run["id"], "COMPLETED")
    store.close()


def test_compare_runs_proves_early_failure_with_same_fixture(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    db_path = tmp_path / "comparison.sqlite3"
    store, request = client(db_path)
    cases = {case["id"]: case["spec"] for case in request("/api/final/cases")["cases"]}
    old_graph = request("/api/final/plan", {"spec": cases["community"]})["graph"]
    new_graph = deepcopy(old_graph)
    tasks = {item["task_id"]: item for item in new_graph["tasks"]}
    tasks["T-04"]["dependencies"] = ["T-01", "T-02", "T-06"]
    tasks["T-03"]["dependencies"] = ["T-01", "T-02", "T-06", "T-04"]
    tasks["T-05"]["dependencies"] = ["T-03"]

    def start(graph, fixture="draft-visible"):
        version = request("/api/final/freeze", {"graph": graph})
        return request("/api/final/runs", {"version_id": version["id"], "fixture": fixture}, status=201)["id"]

    baseline = start(old_graph)
    candidate = start(new_graph)
    failed_before = wait_for(request, baseline, "FAILED")
    failed_after = wait_for(request, candidate, "FAILED")
    assert failed_before["nodes"]["T-03"]["status"] == "PASSED"
    assert failed_after["nodes"]["T-03"]["status"] == "PENDING"
    route = f"/api/final/compare?baseline={baseline}&candidate={candidate}"
    comparison = request(route)
    assert comparison["same_input"] is True
    assert comparison["failure_attempts_earlier"] == 1
    assert [row["id"] for row in comparison["tasks"]] == ["T-03", "T-04", "T-05"]
    assert comparison["candidate"]["first_failure"]["position"] == 4
    assert comparison["baseline"]["first_failure"]["position"] == 5
    assert comparison["candidate"]["first_failure"]["checks"][0]["actual"] == ["note", "draft"]

    normal = start(new_graph, "normal")
    wait_for(request, normal, "WAITING_APPROVAL")
    request(f"/api/final/runs/{normal}/action", {"action": "approve", "comment": "正常输入通过"})
    wait_for(request, normal, "COMPLETED")
    different_input = request(f"/api/final/compare?baseline={baseline}&candidate={normal}")
    assert not different_input["same_input"]
    assert different_input["failure_attempts_earlier"] is None
    request(f"/api/final/compare?baseline={baseline}&candidate={baseline}", status=422)
    store.close()
    reopened, reload = client(db_path)
    assert reload(route) == comparison
    reopened.close()


def test_user_defined_resource_builds_product_and_acceptance_report(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    store, request = client(tmp_path / "resource.sqlite3")
    draft = request("/api/final/intake", {"title": "图书登记", "requirements": ["登记并查看书目"],
                                         "api_resource": "books"})
    plan = request("/api/final/plan", {"spec": draft["spec"]})
    assert plan["graph"]["implementation"]["resource"] == "books"
    graph = plan["graph"]
    for task in graph["tasks"]:
        task["human_gate"] = False
    version = request("/api/final/freeze", {"graph": graph})
    run = request("/api/final/runs", {"version_id": version["id"]}, status=201)
    complete = wait_for(request, run["id"], "COMPLETED")
    assert "RESOURCE = 'books'" in complete["product"]["files"]["app.py"]
    assert len([check for node in complete["nodes"].values() for attempt in node["attempts"]
                for check in attempt["artifact"]["checks"] if check["passed"]]) == 4
    store.close()


def test_one_line_idea_has_proposals_cross_review_and_approved_spec(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    db_path = tmp_path / "ideas.sqlite3"
    store, request = client(db_path)
    request("/api/final/discussions", {"idea": ""}, status=422)
    started = request("/api/final/discussions", {"idea": "我想做一个个人记账网页"}, status=202)
    assert started["status"] == "PROPOSING" and "spec" not in started
    endpoint = "/api/final/discussions/" + started["id"]
    deadline = monotonic() + 4
    discussion = request(endpoint)
    while discussion["status"] != "AWAITING_APPROVAL" and monotonic() < deadline:
        sleep(.03)
        discussion = request(endpoint)
    assert discussion["status"] == "AWAITING_APPROVAL" and "spec" not in discussion
    assert len(discussion["proposals"]) == 5 and len(discussion["critiques"]) == 3
    assert all(item["author"] != item["target"] for item in discussion["critiques"])
    assert "收支" in discussion["consensus"]["requirements"][0]["title"]
    approved = request(endpoint + "/approve", {"operator": "验收员"})
    assert approved["prd"]["idea"] == "我想做一个个人记账网页"
    assert approved["status"] == "DESIGN_REVIEW" and "spec" not in approved
    approved = request(endpoint + "/confirm-design", {"operator": "设计员", "contract": approved["contract"]})
    plan = request("/api/final/plan", {"spec": approved["spec"]})
    assert plan["graph"]["spec"]["context"]["discussion_id"] == started["id"]
    assert any(started["id"] in row["source_refs"] for row in plan["graph"]["trace"])
    store.close()
    reopened, reload = client(db_path)
    assert reload(endpoint) == approved
    reopened.close()


def test_model_rounds_consume_previous_roles_outputs(tmp_path, monkeypatch):
    from p6 import idea_discussion

    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "fixture-key")
    calls = []

    class FakeModel:
        def __init__(self, **kwargs):
            pass

        def call_json(self, role, prompt, **kwargs):
            inputs = json.loads(prompt)
            calls.append((role, inputs))
            if "approved_requirements" in inputs:
                return None, {"resource": "reminders", "fields": [
                    {"name": "text", "label": "提醒正文", "type": "text"}], "read": "list"}
            if "proposals" in inputs:
                if "format_correction" not in inputs:
                    return None, {"title": "课程提醒"}
                return None, {"title": "课程提醒", "requirements": [
                    {"title": "每日提醒", "acceptance": "课程开始前出现提醒"},
                    {"title": "关闭提醒", "acceptance": "关闭后不再显示提醒"}],
                    "decisions": ["先覆盖本地提醒"], "open_questions": []}
            if "target_proposal" in inputs:
                return None, {"concern": "缺少提醒时点", "suggestion": "约定在开始前提醒"}
            if role == "pm":
                return None, {"proposal": {"recommendations": [
                    {"title": "pm 独立建议"}, {"description": "只覆盖第一期"},
                    "确认首次提醒时间", "支持关闭提醒", "二期再评估邮件",
                ]}}
            return None, {"scope": [f"{role} 独立建议", "只覆盖第一期"]}

    monkeypatch.setattr(idea_discussion, "AIClient", FakeModel)
    store, request = client(tmp_path / "models.sqlite3")
    started = request("/api/final/discussions", {"idea": "我想要课表提醒", "mode": "model"}, status=202)
    endpoint = "/api/final/discussions/" + started["id"]
    deadline = monotonic() + 4
    record = request(endpoint)
    while record["status"] != "AWAITING_APPROVAL" and monotonic() < deadline:
        sleep(.03)
        record = request(endpoint)
    assert record["status"] == "AWAITING_APPROVAL"
    assert len(calls) == 10
    critic = next(inputs for role, inputs in calls if role == "tester" and "target_proposal" in inputs)
    assert critic["target_proposal"][0] == "pm 独立建议"
    assert len(critic["target_proposal"]) == 4
    assert len(calls[-1][1]["critiques"]) == 3
    assert "requirements" in calls[-1][1]["format_correction"]
    revision = request(endpoint + "/revise", {"operator": "验收员", "feedback": "不要发送邮件，只做站内提醒"}, status=202)
    revised_endpoint = "/api/final/discussions/" + revision["id"]
    deadline = monotonic() + 4
    while request(revised_endpoint)["status"] != "AWAITING_APPROVAL" and monotonic() < deadline:
        sleep(.03)
    revised = request(revised_endpoint)
    assert revised["status"] == "AWAITING_APPROVAL"
    assert revised["previous_id"] == record["id"] and revised["revision"] == 2
    assert len(calls) == 20 and all("站内提醒" in inputs["feedback"] for _, inputs in calls[10:])
    assert request(endpoint) == record
    before = request(endpoint + "/approve", {"operator": "验收员"})
    after = request(revised_endpoint + "/approve", {"operator": "验收员"})
    before = request(endpoint + "/confirm-design", {"operator": "设计员", "contract": before["contract"]})
    after = request(revised_endpoint + "/confirm-design", {"operator": "设计员", "contract": after["contract"]})
    assert before["spec"]["spec_id"] == after["spec"]["spec_id"]
    assert after["spec"]["context"]["prd_version"] == "2.0"
    store.close()


def test_model_settings_and_connection_check_keep_key_server_side(tmp_path, monkeypatch):
    from p6 import api

    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "server-only-fixture")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_BASE_URL", "https://api.deepseek.com")

    class FakeModel:
        def __init__(self, config):
            assert config.api_key == "server-only-fixture"

        def call_json(self, role, prompt, **kwargs):
            assert role == "pm" and kwargs["timeout_s"] == 15
            return None, {"ok": True}

    monkeypatch.setattr(api, "AIClient", FakeModel)
    store, request = client(tmp_path / "settings.sqlite3")
    assert request("/api/final/discussion-settings") == {"model": "test-model", "online_available": True}
    assert request("/api/final/model-check", {}) == {"model": "test-model", "ok": True}
    monkeypatch.setenv("LLM_MODEL", "deepseek-chat")
    assert "deepseek-flash" in request("/api/final/model-check", {}, status=422)["error"]

    class RejectedModel(FakeModel):
        def call_json(self, *args, **kwargs):
            raise api.SandboxError("contains private metadata", {"status_code": 401})

    monkeypatch.setenv("LLM_MODEL", "deepseek-flash")
    monkeypatch.setattr(api, "AIClient", RejectedModel)
    assert request("/api/final/model-check", {}, status=502)["error"] == "服务商返回 HTTP 401。服务商拒绝了 API 密钥。"
    store.close()


def test_failed_discussion_reports_provider_status_without_printing_credential(tmp_path, monkeypatch):
    from p6 import idea_discussion
    from orchestrator.sandbox.exceptions import SandboxError

    monkeypatch.setenv("LLM_API_KEY", "fixture-token")

    class RejectedModel:
        def __init__(self, config):
            pass

        def call_json(self, *args, **kwargs):
            raise SandboxError("private message fixture-token", {"status_code": 402})

    monkeypatch.setattr(idea_discussion, "AIClient", RejectedModel)
    store, request = client(tmp_path / "failure.sqlite3")
    started = request("/api/final/discussions", {"idea": "记账应用", "mode": "model"}, status=202)
    endpoint = "/api/final/discussions/" + started["id"]
    deadline = monotonic() + 3
    while monotonic() < deadline:
        result = request(endpoint)
        if result["status"] == "FAILED":
            break
        sleep(.03)
    assert result["status"] == "FAILED"
    assert "HTTP 402" in result["error"] and "独立提案" in result["error"]
    assert "fixture-token" not in result["error"]
    store.close()


def test_architect_schema_repair_and_resume_keep_successful_roles(tmp_path, monkeypatch):
    from collections import Counter
    from p6 import idea_discussion

    monkeypatch.setenv("LLM_API_KEY", "fixture")
    proposal_calls = Counter()
    corrections = []

    class Model:
        def __init__(self, config):
            pass

        def call_json(self, role, prompt, **kwargs):
            incoming = json.loads(prompt)
            if "proposals" in incoming:
                return None, {"title": "记账", "requirements": [
                    {"title": "写入", "acceptance": "金额合法时保存"},
                    {"title": "查询", "acceptance": "返回已保存的记录"}],
                    "decisions": ["先做核心路径"], "open_questions": []}
            if "target_proposal" in incoming:
                return None, {"concern": "需要确认输入", "suggestion": "明确边界"}
            proposal_calls[role] += 1
            if role != "architect":
                return None, {"scope": ["第一条", "第二条"]}
            if "format_correction" in incoming:
                corrections.append(role)
            if proposal_calls[role] < 3:
                return None, {"architecture": {"unrecognized": True}}
            return None, {"points": [{"text": "定义数据字段"}, {"description": "明确接口输入"}]}

    monkeypatch.setattr(idea_discussion, "AIClient", Model)
    store, request = client(tmp_path / "resume.sqlite3")
    started = request("/api/final/discussions", {"idea": "记账", "mode": "model"}, status=202)
    path = "/api/final/discussions/" + started["id"]

    def wait_for_discussion(status):
        deadline = monotonic() + 4
        while monotonic() < deadline:
            record = request(path)
            if record["status"] == status:
                return record
            sleep(.03)
        raise AssertionError(record)

    failed = wait_for_discussion("FAILED")
    assert len(failed["proposals"]) == 4 and corrections == ["architect"]
    request(path + "/retry", {}, status=202)
    final = wait_for_discussion("AWAITING_APPROVAL")
    assert final["id"] == started["id"] and len(final["proposals"]) == 5
    assert proposal_calls == Counter(pm=1, architect=3, developer=1, tester=1, ux=1)
    assert final["proposals"][1]["points"] == ["定义数据字段", "明确接口输入"]
    store.close()


def test_review_return_feeds_model_and_replays_only_affected_nodes(tmp_path, monkeypatch):
    from p6 import final_workflow

    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "fixture")

    class EvidenceModel:
        def __init__(self, config):
            pass

        def call_json(self, role, prompt, **kwargs):
            inputs = json.loads(prompt)
            assert role == "tester" and inputs["feedback"] == "重做联调并复验草稿可见性"
            assert any(item["node_id"] == "T-04" and item["checks"] for item in inputs["evidence"])
            return None, {"target_id": "T-03", "diagnosis": "需要补一轮联调证据",
                          "steps": ["重新联调公开流", "复验草稿可见性"]}

    monkeypatch.setattr(final_workflow, "AIClient", EvidenceModel)
    store, request = client(tmp_path / "rework.sqlite3")
    spec = next(case["spec"] for case in request("/api/final/cases")["cases"] if case["id"] == "community")
    graph = request("/api/final/plan", {"spec": spec})["graph"]
    version = request("/api/final/freeze", {"graph": graph})
    run_id = request("/api/final/runs", {"version_id": version["id"]}, status=201)["id"]
    endpoint = "/api/final/runs/" + run_id
    first = wait_for(request, run_id, "WAITING_APPROVAL")
    returned = request(endpoint + "/action", {"action": "reject", "comment": "重做联调并复验草稿可见性"})
    assert returned["status"] == "RETURNED"
    proposal = request(endpoint + "/rework", {"mode": "model"})["rework_proposal"]
    assert proposal["target"] == "T-03" and proposal["mode"] == "model"
    payload = {"operator": "验收员", "proposal_id": proposal["id"], "target": "T-03"}
    request(endpoint + "/rollback", {**payload, "target": "unrelated"}, status=422)
    rerun = request(endpoint + "/rollback", payload)
    assert rerun["active_rework"]["affected"] == ["T-03", "T-04", "T-05"]
    request(endpoint + "/rollback", payload, status=422)
    second = wait_for(request, run_id, "WAITING_APPROVAL")
    assert second["nodes"]["T-01"] == first["nodes"]["T-01"]
    assert len(second["nodes"]["T-03"]["attempts"]) == 2
    assert second["nodes"]["T-03"]["attempts"][0] == first["nodes"]["T-03"]["attempts"][0]
    assert second["nodes"]["T-04"]["attempts"][1]["inputs"]["rework"]["steps"] == proposal["steps"]
    request(endpoint + "/action", {"action": "approve", "comment": "通过"})
    wait_for(request, run_id, "COMPLETED")
    store.close()


def test_engineering_flow_builds_two_projects_and_repairs_real_code(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    database = tmp_path / "engineering.sqlite3"
    store, request = client(database)
    delivered = {}
    for idea, resource, fixture in [
        ("我想做个人记账网页", "entries", "code-defect"),
        ("我想做校园聊天工具", "messages", "normal"),
    ]:
        started = request("/api/final/discussions", {"idea": idea}, status=202)
        topic = "/api/final/discussions/" + started["id"]
        deadline = monotonic() + 4
        while request(topic)["status"] != "AWAITING_APPROVAL" and monotonic() < deadline:
            sleep(.04)
        request(topic + "/confirm-design", {"operator": "设计师", "contract": {}}, status=422)
        draft = request(topic + "/approve", {"operator": "产品经理", "clarification": "输入边界必须可验收"})
        assert draft["status"] == "DESIGN_REVIEW" and "spec" not in draft
        reviewed = request(topic + "/confirm-design", {"operator": "设计师", "contract": draft["contract"]})
        graph = request("/api/final/plan", {"spec": reviewed["spec"]})["graph"]
        assert graph["implementation"]["resource"] == resource
        build_id = graph["implementation"]["build_node"]
        version = request("/api/final/freeze", {"graph": graph})
        run = request("/api/final/runs", {"version_id": version["id"], "fixture": fixture}, status=201)
        endpoint = "/api/final/runs/" + run["id"]
        if fixture == "code-defect":
            failed = wait_for(request, run["id"], "FAILED")
            test_node = next(node_id for node_id, node in failed["nodes"].items() if node["status"] == "FAILED")
            original = failed["nodes"][test_node]["attempts"][0]["artifact"]
            boundary = next(check for check in original["checks"] if check["acceptance_id"] == "AC-BOUNDARY")
            assert boundary["input"]["body"]["amount"] == 0 and boundary["actual"]["status"] == 201
            proposal = request(endpoint + "/rework", {"mode": "local", "comment": "零金额应被拒绝"})["rework_proposal"]
            assert proposal["target"] == build_id
            request(endpoint + "/rollback", {"operator": "质量负责人", "proposal_id": proposal["id"], "target": build_id})
        ready = wait_for(request, run["id"], "WAITING_APPROVAL")
        if fixture == "code-defect":
            new = ready["nodes"][test_node]["attempts"][-1]["artifact"]
            corrected = next(check for check in new["checks"] if check["acceptance_id"] == "AC-BOUNDARY")
            assert corrected["input"] == boundary["input"] and corrected["actual"]["status"] == 422
            assert new["product_sha256"]["acceptance.json"] == original["product_sha256"]["acceptance.json"]
            assert new["product_sha256"]["rules.py"] != original["product_sha256"]["rules.py"]
            assert ready["fixture"] == fixture
        request(endpoint + "/action", {"action": "approve", "operator": "老师", "comment": "通过独立验收"})
        wait_for(request, run["id"], "COMPLETED")
        with ZipFile(BytesIO(request(endpoint + "/delivery"))) as archive:
            assert archive.testzip() is None
            files = set(archive.namelist())
            assert {"app.py", "index.html", "rules.py", "acceptance.json", "workflow.json", "design-spec.json",
                    "runtime-events.json", "verification.json"} <= files
            assert ("rework.diff" in files) == (fixture == "code-defect")
            delivered[resource] = json.loads(archive.read("contract.json"))
    assert delivered["entries"]["read"] == "sum" and delivered["messages"]["read"] == "filter"
    store.close()


def test_online_p4_receives_failed_check_and_changes_source_without_changing_acceptance(monkeypatch):
    from types import SimpleNamespace
    from p6 import product_delivery
    from p6.engineering_contract import propose_contract, validate_contract

    monkeypatch.setenv("LLM_API_KEY", "test-model-key")
    contract = validate_contract(propose_contract("记账"), ["FR-1", "FR-2"])
    implementation = {"kind": "contract", "contract": contract, "title": "记账", "mode": "model"}
    implementation["files"] = product_delivery.files_for(implementation)

    class FakeDeveloper:
        def __init__(self, config):
            assert config.api_key

        def call_json(self, role, prompt, **kwargs):
            data = json.loads(prompt)
            assert role == "developer"
            if data["feedback"]:
                assert data["feedback"]["failed_checks"][0]["actual"]["status"] == 201
                assert "VALIDATED = ('category',)" in data["prior_rules"]
            return SimpleNamespace(call_id="call-fixture"), {"validated_fields": ["amount", "category"]}

    monkeypatch.setattr(product_delivery, "AIClient", FakeDeveloper)
    run = {"id": "RUN-online-fixture", "fixture": "code-defect"}
    task = {"task_id": "T-BUILD"}
    before, old = product_delivery.develop_contract(run, task, 1, implementation)
    checks = product_delivery.verify_product(before, "code-defect", ())
    run.update(prior_product={"files": before}, active_rework={"failed_checks": [
        next(item for item in checks if item["acceptance_id"] == "AC-BOUNDARY")
    ]})
    after, new = product_delivery.develop_contract(run, task, 2, implementation)
    assert old["acceptance_sha256"] == new["acceptance_sha256"]
    assert new["mode"] == "online-contract" and new["call_id"] == "call-fixture"
    assert "+VALIDATED = ('amount', 'category')" in new["patch"]
    assert all(item["passed"] for item in product_delivery.verify_product(after, "code-defect", ()))
