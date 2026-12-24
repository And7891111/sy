"""诚实验收分级与人工门禁字段的回归测试。"""
import json
import sqlite3
import types

import pytest

from orchestrator.sandbox.exceptions import SandboxError
from p6.acceptance_suite import run_workspace_checks
from p6.workflow_trials import WorkflowTrials, classify_node, render_trial_log


def graph():
    return {"graph_id": "verification-demo", "brief_id": "BRIEF-verification-demo",
            "review_brief": {"brief_id": "BRIEF-verification-demo", "project_name": "分级演示",
                             "goal": "演示", "constraints": "", "requirements": []},
            "name": "分级演示", "tasks": [
        {"task_id": "A", "title": "需求", "role": "requirement", "deliverable": "需求说明", "dependencies": []},
        {"task_id": "B", "title": "审批", "role": "reviewer", "deliverable": "审批决定", "dependencies": ["A"]},
        {"task_id": "C", "title": "复盘", "role": "observer", "deliverable": "事件记录", "dependencies": ["B"]},
    ]}


def _reaching_gate(tmp_path, name="gate.db"):
    service = WorkflowTrials(tmp_path / name)
    version = service.freeze(graph())
    record = service.create_trial(version["id"])
    record = service.act(record["id"], "advance", len(record["events"]))
    record = service.act(record["id"], "advance", len(record["events"]))
    assert record["status"] == "WAITING_HUMAN"
    return service, record


def test_local_dev_fallback_is_l1_local_rule(tmp_path, monkeypatch):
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
    assert node["verification"] == {
        "level": "L1", "mode": "local-rule",
        "unverified_scopes": ["真实开发产物", "业务验收"],
    }
    fallback = next(event for event in record["events"] if event["type"] == "DEV_FALLBACK")
    assert fallback["verification_level"] == "L1"
    assert "verification=L1(mode=local-rule)" in render_trial_log(record)


def test_real_dev_and_workspace_pytest_are_l2(tmp_path, monkeypatch):
    import orchestrator.sandbox.dev_agent as dev_agent

    class FakeImplementation:
        mode = "real"
        notes = "done"
        files = (types.SimpleNamespace(path="app.py", rationale="实现"),)
        usage = {"total_tokens": 12}

    class FakeAgent:
        def implement(self, *args, **kwargs):
            workspace = args[1]
            workspace.workspace_dir.mkdir(parents=True, exist_ok=True)
            (workspace.workspace_dir / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            (workspace.workspace_dir / "test_app.py").write_text(
                "def test_value():\n    assert 1 == 1\n", encoding="utf-8"
            )
            return FakeImplementation()

    monkeypatch.setattr(dev_agent, "DevAgent", FakeAgent)
    monkeypatch.setenv("P6_DEV_AGENT", "1")

    draft = {"graph_id": "dev-test", "name": "开发与测试", "tasks": [
        {"task_id": "A", "title": "开发", "role": "developer", "deliverable": "源码", "dependencies": []},
        {"task_id": "B", "title": "验证", "role": "tester", "deliverable": "测试报告", "dependencies": ["A"]},
    ]}
    service = WorkflowTrials(tmp_path / "real.db")
    version = service.freeze(draft)
    created = service.create_trial(version["id"])
    record = service.act(created["id"], "advance", len(created["events"]))
    assert record["nodes"]["A"]["verification"]["level"] == "L2"
    assert record["nodes"]["A"]["verification"]["mode"] == "real"
    assert record["nodes"]["A"]["verification"]["unverified_scopes"] == ["工作区测试"]

    record = service.act(record["id"], "advance", len(record["events"]))
    assert record["nodes"]["B"]["status"] == "PASSED"
    assert record["nodes"]["B"]["verification"] == {
        "level": "L2", "mode": "real", "unverified_scopes": [],
    }


def test_human_gate_fields_and_levels(tmp_path):
    service, record = _reaching_gate(tmp_path)
    rid = record["id"]
    gate_event = next(event for event in record["events"] if event["type"] == "HUMAN_GATE")
    assert gate_event.get("challenge_id")

    record = service.act(rid, "approve", len(record["events"]),
                         operator="验收人", comment="已核对", evidence_refs=["evidence/ac-1.json"])
    gate = record["nodes"]["B"]["gate"]
    assert gate["decision"] == "approve"
    assert gate["operator"] == "验收人"
    assert gate["comment"] == "已核对"
    assert gate["evidence_refs"] == ["evidence/ac-1.json"]
    approved = next(event for event in record["events"] if event["type"] == "APPROVED")
    assert approved["operator"] == "验收人"
    assert approved["evidence_refs"] == ["evidence/ac-1.json"]
    assert record["nodes"]["B"]["verification"] == {
        "level": "L3", "mode": "human", "unverified_scopes": [],
    }

    service2, record2 = _reaching_gate(tmp_path, "gate2.db")
    record2 = service2.act(record2["id"], "approve", len(record2["events"]))
    assert record2["nodes"]["B"]["verification"] == {
        "level": "L2", "mode": "human", "unverified_scopes": ["人工签收证据"],
    }
    assert "operator" not in next(e for e in record2["events"] if e["type"] == "APPROVED")


def test_gate_challenge_is_enforced_only_when_required(tmp_path):
    service, record = _reaching_gate(tmp_path, "challenge.db")
    rid = record["id"]
    challenge = next(e["challenge_id"] for e in record["events"] if e["type"] == "HUMAN_GATE")
    saved = service.get(rid)
    saved["require_gate_challenge"] = True
    with sqlite3.connect(service.db_path) as db:
        db.execute("UPDATE workflow_trials SET record=? WHERE id=?",
                   (json.dumps(saved, ensure_ascii=False, sort_keys=True), rid))

    with pytest.raises(ValueError, match="一次性确认令牌"):
        service.act(rid, "approve", len(saved["events"]))
    with pytest.raises(ValueError, match="一次性确认令牌"):
        service.act(rid, "approve", len(saved["events"]), challenge_id="wrong")
    record = service.act(rid, "approve", len(saved["events"]), challenge_id=challenge)
    assert record["nodes"]["B"]["gate"]["challenge_id"] == challenge
    assert challenge in record["consumed_challenges"]


def test_invalid_evidence_refs_rejected(tmp_path):
    service, record = _reaching_gate(tmp_path, "refs.db")
    with pytest.raises(ValueError, match="证据引用须为字符串数组"):
        service.act(record["id"], "approve", len(record["events"]), evidence_refs="not-a-list")


def test_attach_review_checks_version_digest(tmp_path):
    service = WorkflowTrials(tmp_path / "review.db")
    version = service.freeze(graph())
    created = service.create_trial(version["id"])
    record = service.act(created["id"], "advance", len(created["events"]))
    _, context = service.review_input(record["id"], "A")
    assert context["version_digest"] == version["digest"]

    review = {"review_id": "R-1", "status": "SUCCEEDED", "role": "product",
              "input": {"workflow_node": context}, "result": {"summary": "ok"}}
    updated = service.attach_review(record["id"], "A", review)
    assert updated["nodes"]["A"]["reviews"][0]["version_digest"] == version["digest"]

    bad_context = {**context, "version_digest": "tampered"}
    bad_review = {**review, "review_id": "R-2", "input": {"workflow_node": bad_context}}
    with pytest.raises(ValueError, match="版本摘要不匹配"):
        service.attach_review(record["id"], "A", bad_review)


def test_compile_only_case_is_marked_and_log_lists_unverified(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    report = run_workspace_checks(str(workspace))
    assert report["passed"] is True
    pytest_case = next(case for case in report["cases"] if case["name"] == "工作区 pytest")
    assert pytest_case["scope"] == "compile-only"
    assert pytest_case["verification_level"] == "L1"
    assert report["unverified_scopes"] == ["工作区业务测试（未附带测试文件）"]

    assert classify_node(None)["level"] == "L1"
    service, record = _reaching_gate(tmp_path, "log.db")
    log = render_trial_log(record)
    assert "verification=" in log
    assert "unverified_scopes=" in log
