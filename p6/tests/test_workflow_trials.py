import copy
import pytest

from p6.workflow_trials import WorkflowTrials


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
