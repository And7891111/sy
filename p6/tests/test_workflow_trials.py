import copy
import pytest

from orchestrator.sandbox.exceptions import SandboxError
from p6.workflow_trials import WorkflowTrials, render_trial_log


def graph():
    return {"graph_id": "course-demo", "name": "课程案例", "tasks": [
        {"task_id": "A", "title": "需求", "role": "requirement", "deliverable": "需求说明", "dependencies": []},
        {"task_id": "B", "title": "审批", "role": "reviewer", "deliverable": "审批决定", "dependencies": ["A"]},
        {"task_id": "C", "title": "复盘", "role": "observer", "deliverable": "事件记录", "dependencies": ["B"]},
    ]}


def test_versioned_trial_and_event_history(tmp_path):
    path = tmp_path / "workflow.db"
    service = WorkflowTrials(path)
    draft = graph()
    v1 = service.freeze(draft)
    assert service.freeze(copy.deepcopy(draft))["id"] == v1["id"]
    record = service.create_trial(v1["id"])
    rid = record["id"]
    draft["tasks"][0]["title"] = "更新后的需求"
    v2 = service.freeze(draft)
    assert v2["revision"] == 2 and v1["digest"] != v2["digest"]

    def act(action):
        nonlocal record
        record = service.act(rid, action, len(record["events"]))

    act("pause")
    assert record["status"] == "PAUSED"
    act("resume")
    act("advance")
    assert record["nodes"]["A"]["status"] == "PASSED"
    act("advance")
    assert record["status"] == "WAITING_HUMAN"
    assert record["nodes"]["C"]["status"] == "PENDING"
    with pytest.raises(ValueError):
        service.act(rid, "advance", len(record["events"]))
    with pytest.raises(ValueError):
        service.act(rid, "approve", 0)
    act("approve")
    act("advance")
    saved = WorkflowTrials(path).get(rid)
    assert saved == record
    assert saved["status"] == "COMPLETED"
    assert saved["version"]["snapshot"]["tasks"][0]["title"] == "需求"
    assert saved["events"][-1]["type"] == "TRIAL_COMPLETED"


def test_cyclic_draft_cannot_be_locked(tmp_path):
    service = WorkflowTrials(tmp_path / "workflow.db")
    draft = graph()
    draft["tasks"][0]["dependencies"] = ["C"]
    with pytest.raises(ValueError):
        service.freeze(draft)
    assert service.versions() == []


def test_trial_http_routes(tmp_path, monkeypatch):
    import io
    import json
    from p6.api import make_handler
    from p6.store import P6Store
    from p6.studio_reviews import StudioReviews
    from p6.tests.test_studio_reviews import BRIEF, FixtureClient

    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    monkeypatch.setattr("p6.api.StudioReviews", lambda path: StudioReviews(path, FixtureClient))
    store = P6Store(tmp_path / "http.sqlite")
    try:
        cls = make_handler(store)

        def request(method, path, body=None):
            handler = cls.__new__(cls)
            handler.path = path
            payload = json.dumps(body or {}).encode()
            handler.headers = {"Content-Length": str(len(payload)), "Content-Type": "application/json"}
            handler.rfile = io.BytesIO(payload)
            result = []
            handler._send_json = lambda status, value: result.append((status, value))
            getattr(handler, "do_" + method)()
            return result[0]

        version_path = "/api/studio/workflow-versions"
        trial_path = "/api/studio/workflow-trials"
        draft = graph()
        draft.update(brief_id=BRIEF["brief_id"], review_brief=BRIEF)
        status, result = request("POST", version_path, {"graph": draft})
        assert status == 200
        version_id = result["version"]["id"]
        assert request("GET", version_path)[1]["versions"][0]["id"] == version_id
        status, result = request("POST", trial_path, {"version_id": version_id})
        assert status == 201
        trial_id = result["trial"]["id"]
        status, result = request("POST", f"{trial_path}/{trial_id}/action", {"action": "advance", "expected_seq": 1})
        assert status == 200 and result["trial"]["nodes"]["A"]["status"] == "PASSED"
        assert request("GET", f"{trial_path}/{trial_id}")[1]["trial"] == result["trial"]
        assert request("GET", trial_path)[1]["trials"][0]["id"] == trial_id
        review_path = f"{trial_path}/{trial_id}/node-review"
        assert request("POST", review_path, {"node_id": "B"})[0] == 422
        status, result = request("POST", review_path, {"node_id": "A"})
        assert status == 200
        trial = result["trial"]
        evidence = trial["nodes"]["A"]["reviews"][0]
        assert evidence["status"] == "SUCCEEDED"
        assert trial["events"][-1]["review_id"] == evidence["review_id"]
        review = request("GET", "/api/studio/reviews/" + evidence["review_id"])[1]["review"]
        assert review["input"]["workflow_node"]["version_id"] == version_id
        assert review["input"]["workflow_node"]["node_id"] == "A"
        assert request("GET", f"{trial_path}/{trial_id}")[1]["trial"] == trial
    finally:
        store.close()


def test_acceptance_failure_retry_and_downstream_gate(tmp_path):
    draft = graph()
    draft["tasks"][1].update(role="tester", test_suite="campus-registration")
    db_path = tmp_path / "acceptance.sqlite"
    service = WorkflowTrials(db_path)
    version = service.freeze(draft)
    record = service.create_trial(version["id"], "capacity-defect")
    rid = record["id"]
    record = service.act(rid, "advance", len(record["events"]))
    record = service.act(rid, "advance", len(record["events"]))
    assert record["status"] == "FAILED_TEST"
    assert record["nodes"]["C"]["status"] == "PENDING"
    failure = record["nodes"]["B"]["test_attempts"][0]
    assert failure["cases"][-1]["actual"] == {"result": "accepted", "count": 3}
    assert failure["cases"][-1]["expected"] == {"result": "full", "count": 2}
    with pytest.raises(ValueError):
        service.act(rid, "advance", len(record["events"]))
    record = service.act(rid, "retry_test", len(record["events"]), "healthy")
    attempts = record["nodes"]["B"]["test_attempts"]
    assert attempts[0] == failure and not attempts[0]["passed"]
    assert attempts[1]["attempt_no"] == 2 and attempts[1]["passed"]
    assert all(case["passed"] for case in attempts[1]["cases"])
    record = service.act(rid, "advance", len(record["events"]))
    assert record["status"] == "COMPLETED"
    assert WorkflowTrials(db_path).get(rid) == record
    assert record["digest"] == version["digest"]
    assert [e["type"] for e in record["events"] if e["type"].startswith("TEST_")] == [
        "TEST_FAILED", "TEST_RETRY", "TEST_PASSED"
    ]


def test_dev_agent_failure_is_not_marked_passed(tmp_path, monkeypatch):
    """开发 Agent 抛异常必须让节点转 FAILED，而不是伪装成 PASSED。"""
    import orchestrator.sandbox.dev_agent as dev_agent

    calls = []

    class ExplodingAgent:
        def implement(self, *args, **kwargs):
            calls.append(1)
            raise RuntimeError("API 连接失败")

    monkeypatch.setattr(dev_agent, "DevAgent", ExplodingAgent)
    monkeypatch.setenv("P6_DEV_AGENT", "1")

    db_path = tmp_path / "dev-failure.db"
    service = WorkflowTrials(db_path)
    draft = graph()
    draft["tasks"][0]["role"] = "developer"
    version = service.freeze(draft)
    record = service.create_trial(version["id"])

    record = service.act(record["id"], "advance", len(record["events"]))
    assert calls, "应实际调用开发 Agent"
    assert record["status"] == "FAILED"
    assert record["failed_node"] == "A"
    node = record["nodes"]["A"]
    assert node["status"] == "FAILED"
    assert "RuntimeError" in node["evidence"]
    assert "API 连接失败" in node["evidence"]
    assert "已按规则放行" not in node["evidence"]
    failure_events = [e for e in record["events"] if e["type"] == "DEV_FAILED"]
    assert len(failure_events) == 1
    assert failure_events[0]["error_type"] == "RuntimeError"
    assert WorkflowTrials(db_path).get(record["id"])["status"] == "FAILED"

    # 人工修复后重试：节点回到 PENDING，可继续推进至完成
    monkeypatch.setattr(dev_agent, "DevAgent", lambda: object())
    monkeypatch.setenv("P6_DEV_AGENT", "0")
    record = service.act(record["id"], "retry_dev", len(record["events"]))
    assert record["status"] == "RUNNING"
    assert record["nodes"]["A"]["status"] == "PASSED"
    # 调度器一次推进一波：下一次 advance 才派发依赖 A 的审批节点
    record = service.act(record["id"], "advance", len(record["events"]))
    assert record["status"] == "WAITING_HUMAN"
    record = service.act(record["id"], "approve", len(record["events"]))
    record = service.act(record["id"], "advance", len(record["events"]))
    assert record["status"] == "COMPLETED"
    assert [e["type"] for e in record["events"] if e["type"].startswith("DEV_")] == [
        "DEV_FAILED", "DEV_RETRY"
    ]


def test_developer_success_is_marked_passed_once(tmp_path, monkeypatch):
    """开发节点成功后必须落 PASSED，避免下次 advance 重复派发同一任务。"""
    import types
    import orchestrator.sandbox.dev_agent as dev_agent

    calls = []

    class FakeImplementation:
        mode = "mock"
        notes = "done"
        files = (types.SimpleNamespace(path="app/x.py", rationale="实现"),)
        patch = ""
        usage = {}

    class FakeAgent:
        def implement(self, *args, **kwargs):
            calls.append(args[0].task_id)
            return FakeImplementation()

    monkeypatch.setattr(dev_agent, "DevAgent", FakeAgent)
    monkeypatch.setenv("P6_DEV_AGENT", "1")

    service = WorkflowTrials(tmp_path / "dev-once.db")
    draft = graph()
    draft["tasks"][0]["role"] = "developer"
    version = service.freeze(draft)
    record = service.create_trial(version["id"])

    record = service.act(record["id"], "advance", len(record["events"]))
    assert record["nodes"]["A"]["status"] == "PASSED"
    assert record["nodes"]["A"]["evidence"].startswith("开发 Agent 已生成")
    checked = [e for e in record["events"] if e["type"] == "NODE_CHECKED" and e["node_id"] == "A"]
    assert len(checked) == 1

    # 下一轮推进不应再次执行已通过的开发节点
    before = len(calls)
    service.act(record["id"], "advance", len(record["events"]))
    assert len(calls) == before


def test_tester_without_workspace_does_not_fake_pass(tmp_path):
    """TEST 节点若拿不到开发工作区，必须失败，不能写假绿灯。"""
    service = WorkflowTrials(tmp_path / "tester.db")
    draft = graph()
    draft["tasks"][1].update(role="tester", dependencies=["A"])
    version = service.freeze(draft)
    record = service.create_trial(version["id"])
    record = service.act(record["id"], "advance", len(record["events"]))
    assert record["nodes"]["A"]["status"] == "PASSED"
    # B 依赖 A（requirement，无 workspace），应判 FAILED_TEST 而非 PASSED
    record = service.act(record["id"], "advance", len(record["events"]))
    assert record["nodes"]["B"]["status"] == "FAILED_TEST"
    assert "无法验收" in record["nodes"]["B"]["evidence"]


def test_developer_usage_is_recorded_in_trial_events(tmp_path, monkeypatch):
    """模型调用的 token 用量必须进入试运行记录，供成本展示。"""
    import types
    import orchestrator.sandbox.dev_agent as dev_agent

    class FakeImplementation:
        mode = "real"
        notes = "done"
        files = (types.SimpleNamespace(path="app/x.py", rationale="实现"),)
        patch = ""
        usage = {}
        usage = {"prompt_tokens": 120, "completion_tokens": 80, "total_tokens": 200}

    class FakeAgent:
        def implement(self, *args, **kwargs):
            return FakeImplementation()

    monkeypatch.setattr(dev_agent, "DevAgent", FakeAgent)
    monkeypatch.setenv("P6_DEV_AGENT", "1")

    service = WorkflowTrials(tmp_path / "usage.db")
    draft = graph()
    draft["tasks"][0]["role"] = "developer"
    version = service.freeze(draft)
    record = service.act(version["id"] and service.create_trial(version["id"])["id"],
                         "advance", 1)
    # 用 get 取最新记录，事件序号随之变化
    record = service.get(record["id"])
    usage_events = [e for e in record["events"] if e.get("usage")]
    assert usage_events
    assert usage_events[0]["usage"]["total_tokens"] == 200
    node_usage = record["nodes"]["A"]["implementation"]["usage"]
    assert node_usage["prompt_tokens"] == 120


def test_render_trial_log_uses_real_events_and_evidence(tmp_path):
    service = WorkflowTrials(tmp_path / "log.db")
    version = service.freeze(graph())
    record = service.create_trial(version["id"])
    record = service.act(record["id"], "advance", len(record["events"]))
    log = render_trial_log(record)
    assert "[TRIAL]" in log and "[EVENTS]" in log and "[NODES]" in log
    assert "id=" + record["id"] in log
    assert "NODE_STARTED" in log and "NODE_CHECKED" in log
    assert "A title=需求 role=requirement status=PASSED" in log
    assert "nodes=3" in log and "passed=1" in log


def test_dev_agent_quota_error_falls_back_to_local_rule(tmp_path, monkeypatch):
    import orchestrator.sandbox.dev_agent as dev_agent

    class QuotaAgent:
        def implement(self, *args, **kwargs):
            raise SandboxError("模型网关拒绝请求（HTTP 402）", {"status_code": 402})

    monkeypatch.setattr(dev_agent, "DevAgent", QuotaAgent)
    monkeypatch.setenv("P6_DEV_AGENT", "1")
    monkeypatch.setenv("P6_DEV_AGENT_AVAILABLE", "1")

    draft = graph()
    draft["tasks"][0]["role"] = "developer"
    service = WorkflowTrials(tmp_path / "fallback.db")
    version = service.freeze(draft)
    created = service.create_trial(version["id"])
    record = service.act(created["id"], "advance", len(created["events"]))

    node = record["nodes"]["A"]
    assert node["status"] == "PASSED"
    assert "本地规则补跑" in node["evidence"]
    assert node["verification"]["level"] == "L1"
    assert node["verification"]["mode"] == "local-rule"
    assert node["verification"]["unverified_scopes"]
    assert record["status"] != "FAILED"
    types = [event["type"] for event in record["events"]]
    assert "DEV_FAILED" in types and "DEV_FALLBACK" in types
    fallback = next(event for event in record["events"] if event["type"] == "DEV_FALLBACK")
    assert fallback["mode"] == "local-rule"
    assert "402" in fallback["error"]
