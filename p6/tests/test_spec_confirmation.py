import io
import json

from p6.api import make_handler
from p6.final_workflow import generate_spec_from_brief
from p6.store import P6Store


BRIEF = {
    "project_name": "校园笔记",
    "brief_id": "BRIEF-SPEC-TEST",
    "goal": "支持笔记查询",
    "target_users": "学生",
    "constraints": "只用测试数据",
    "template_id": "TPL-SE-WORKFLOW",
    "template_version": "3.0",
    "requirements": [
        {"requirement_id": "REQ-001", "title": "笔记查询", "acceptance_id": "AC-001",
         "acceptance_criteria": "查询后显示匹配笔记"},
        {"requirement_id": "REQ-002", "title": "笔记收藏", "acceptance_id": "AC-002",
         "acceptance_criteria": "收藏后出现在收藏列表"},
    ],
}


def test_generate_spec_keeps_req_ac_traceability(monkeypatch):
    from types import SimpleNamespace
    import p6.final_workflow as fw
    monkeypatch.setattr(fw.AIConfig, "from_env", staticmethod(lambda: SimpleNamespace(api_key="")))
    result = generate_spec_from_brief(BRIEF)
    spec = result["spec"]
    assert result["mode"] == "local"
    assert [r["requirement_id"] for r in spec["requirements"]] == ["REQ-001", "REQ-002"]
    assert spec["requirements"][0]["acceptance_ids"] == ["AC-001"]
    assert spec["requirements"][0]["description"] == "查询后显示匹配笔记"
    assert spec["context"]["brief_id"] == "BRIEF-SPEC-TEST"
    assert all("REQ-001" in s["requirement_ids"] or "REQ-002" in s["requirement_ids"]
               for s in spec["stages"] if s.get("requirement_ids"))


def test_generate_spec_rejects_invalid_brief():
    try:
        generate_spec_from_brief({"project_name": "", "requirements": []})
    except ValueError:
        return
    raise AssertionError("expected ValueError for invalid brief")


def _request(store, method, path, body=None):
    handler = make_handler(store).__new__(make_handler(store))
    handler.path = path
    raw = json.dumps(body or {}).encode()
    handler.headers = {"Content-Length": str(len(raw)), "Content-Type": "application/json"}
    handler.rfile = io.BytesIO(raw)
    result = []
    handler._send_json = lambda status, value: result.append((status, value))
    handler._send_error = lambda status, message: result.append((status, {"ok": False, "error": message}))
    getattr(handler, "do_" + method)()
    return result[0]


def test_generate_then_confirm_then_review_gate(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    store = P6Store(tmp_path / "spec.sqlite")
    try:
        status, payload = _request(store, "POST", "/api/specs/generate", {"brief": BRIEF})
        assert status == 200 and payload["ok"] is True
        spec = payload["spec"]

        unconfirmed = _request(store, "POST", "/api/studio/review",
                               {"role": "product", "brief": BRIEF, "spec_id": spec["spec_id"]})
        assert unconfirmed[0] == 409

        status, rec = _request(store, "POST", "/api/specs/confirm", {
            "spec_id": spec["spec_id"], "title": spec["title"],
            "requirement_baseline": {**BRIEF, "baseline_status": "CONFIRMED"},
        })
        assert status == 200 and rec["spec_id"] == spec["spec_id"]
        assert store.get_spec(spec["spec_id"]) is not None
    finally:
        store.close()


def test_revise_applies_feedback_to_requirements(tmp_path):
    import time
    from p6.idea_discussion import IdeaDiscussions
    from p6.workflow_trials import WorkflowTrials
    store = WorkflowTrials(tmp_path / "revise.sqlite")
    try:
        disc = IdeaDiscussions(store)
        rec = disc.start({"idea": "校园笔记", "brief": BRIEF, "mode": "local"})
        for _ in range(40):
            cur = disc.get(rec["id"])
            if cur["status"] not in {"PROPOSING", "CRITIQUING", "SYNTHESIZING"}:
                break
            time.sleep(0.05)
        first = disc.get(rec["id"])
        assert first["status"] == "AWAITING_APPROVAL"
        assert [r["title"] for r in first["consensus"]["requirements"]] == ["笔记查询", "笔记收藏"]
        assert first["consensus"]["requirements"][0]["requirement_id"] == "REQ-001"

        revised = disc.revise(rec["id"], {
            "feedback": "删除笔记收藏；增加笔记分类", "operator": "评审"})
        assert revised["revision"] == 2
        assert revised["brief"] == BRIEF
        for _ in range(40):
            cur = disc.get(revised["id"])
            if cur["status"] not in {"PROPOSING", "CRITIQUING", "SYNTHESIZING"}:
                break
            time.sleep(0.05)
        second = disc.get(revised["id"])
        assert second["status"] == "AWAITING_APPROVAL"
        titles = [r["title"] for r in second["consensus"]["requirements"]]
        assert "笔记收藏" not in titles
        assert "笔记分类" in titles
        assert second["consensus"]["requirements"][0]["requirement_id"] == "REQ-001"
    finally:
        del store
