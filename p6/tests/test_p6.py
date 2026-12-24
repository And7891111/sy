"""Tests for the P6 persistence and API skeleton."""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from http.server import ThreadingHTTPServer

from orchestrator.core.events import EventType, RuntimeEvent
from orchestrator.core.run_records import NodeOutcome, NodeRunRecord, RunOutcome, RunRecord

from p6.api import make_handler, probe_dev_agent
from p6.ingest import ingest_demo
from p6.store import P6Store


def test_store_persists_run_nodes_events_and_artifacts(tmp_path):
    db_path = tmp_path / "p6.sqlite3"
    store = P6Store(db_path)
    store.save_run(
        RunRecord(
            run_id="R-TEST",
            graph_id="G-TEST",
            graph_version="1.0",
            status=RunOutcome.RUNNING,
            created_at="2026-01-01T00:00:00Z",
        )
    )
    store.save_node_run(
        "R-TEST",
        NodeRunRecord(
            run_id="R-TEST",
            task_id="T-01",
            attempt_no=1,
            input_snapshot={"x": 1},
            started_at="2026-01-01T00:00:01Z",
            outcome=NodeOutcome.SUCCEEDED,
            result={"ok": True},
        ),
    )
    store.append_event(
        RuntimeEvent(
            event_id="R-TEST-000001",
            run_id="R-TEST",
            sequence=1,
            event_type=EventType.RUN_STARTED,
            timestamp="2026-01-01T00:00:00Z",
            payload={"graph_id": "G-TEST"},
        )
    )
    store.bind_artifact(
        "R-TEST", node_id="T-01", attempt_no=1, reference="artifacts/T-01.md"
    )
    store.add_evidence(
        run_id="R-TEST", evidence_type="report", reference="artifacts/report.md"
    )
    store.close()

    reopened = P6Store(db_path)
    run = reopened.get_run("R-TEST")
    assert run is not None
    assert run.status is RunOutcome.RUNNING
    assert len(run.node_runs) == 1
    assert run.node_runs[0].result == {"ok": True}
    assert len(reopened.list_events("R-TEST")) == 1
    assert len(reopened.list_artifacts("R-TEST")) == 1
    assert len(reopened.list_evidence("R-TEST")) == 1
    reopened.close()


def test_ingest_demo_populates_p6_store(tmp_path):
    store = P6Store(tmp_path / "ingest.sqlite3")
    summary = ingest_demo(store)
    counts = store.counts()
    assert summary["run_id"] == "R-A3-DEMO"
    assert counts["runs"] >= 1
    assert counts["nodes"] >= 5
    assert counts["events"] >= 10
    assert counts["artifacts"] >= 5
    assert counts["snapshots"] >= 1
    assert store.get_snapshot("R-A3-DEMO") is not None
    store.close()


def test_spec_confirm_persists_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    store = P6Store(tmp_path / "specs.sqlite3")
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    pending = {
        "spec_id": "SPEC-HTTP-001",
        "task_id": "T-001",
        "title": "校园二手物品平台",
        "confirmed_at": "2026-12-07T00:00:00+00:00",
        "stages": [{"stage_id": "S-1"}],
        "requirement_baseline": {"baseline_status": "CONFIRMED"},
    }

    def post(payload):
        request = urllib.request.Request(
            base + "/api/specs/confirm",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        payload = dict(pending)
        first = post(payload)
        assert first["ok"] is True
        assert first["confirmed_at"] == payload["confirmed_at"]

        payload["title"] = "重复确认"
        second = post(payload)
        assert second["ok"] is True
        assert second["confirmed_at"] == payload["confirmed_at"]

        with urllib.request.urlopen(base + "/api/specs/confirm", timeout=5) as response:
            listed = json.loads(response.read().decode("utf-8"))
        assert [item["spec_id"] for item in listed["specs"]] == ["SPEC-HTTP-001"]
        assert listed["specs"][0]["title"] == "重复确认"
        assert listed["specs"][0]["stages"] == [{"stage_id": "S-1"}]
        assert listed["specs"][0]["requirement_baseline"] == {"baseline_status": "CONFIRMED"}

        with urllib.request.urlopen(
            base + "/api/specs/SPEC-HTTP-001", timeout=5
        ) as response:
            detail = json.loads(response.read().decode("utf-8"))
        assert detail["spec"]["spec_id"] == "SPEC-HTTP-001"
        assert store.counts()["spec_confirmations"] == 1
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        store.close()


def test_api_health_and_runs(tmp_path, monkeypatch):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    store = P6Store(tmp_path / "api.sqlite3")
    ingest_demo(store)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"

    try:
        with urllib.request.urlopen(base + "/api/health", timeout=5) as response:
            health = json.loads(response.read().decode("utf-8"))
        assert health["ok"] is True
        assert health["service"] == "p6-skeleton"

        with urllib.request.urlopen(base + "/api/runs", timeout=5) as response:
            runs = json.loads(response.read().decode("utf-8"))
        assert runs["ok"] is True
        assert any(item["run_id"] == "R-A3-DEMO" for item in runs["runs"])

        with urllib.request.urlopen(
            base + "/api/evidence/search?q=R-A3-DEMO", timeout=5
        ) as response:
            evidence = json.loads(response.read().decode("utf-8"))
        assert evidence["ok"] is True
        assert evidence["results"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        store.close()


def test_probe_dev_agent_sets_local_mode_when_disabled(monkeypatch):
    monkeypatch.setenv("P6_DEV_AGENT", "0")
    monkeypatch.setenv("P6_DEV_AGENT_AVAILABLE", "1")
    status = probe_dev_agent()
    assert status["available"] is False
    assert status["mode"] == "local-rule"
    assert os.environ["P6_DEV_AGENT_AVAILABLE"] == "0"


def test_probe_dev_agent_auto_enables_with_configured_key(monkeypatch):
    import orchestrator.sandbox.ai_client as ai_client

    class FakeClient:
        mode = "real"

        def call(self, *args, **kwargs):
            return "OK"

    monkeypatch.delenv("P6_DEV_AGENT", raising=False)
    monkeypatch.delenv("P6_DEV_AGENT_AUTO", raising=False)
    monkeypatch.setattr(ai_client, "_load_dotenv", lambda *a, **k: {"LLM_API_KEY": "sk-test"})
    monkeypatch.setattr(ai_client, "AIClient", FakeClient)
    status = probe_dev_agent()
    assert os.environ["P6_DEV_AGENT"] == "1"
    assert status["available"] is True
    assert status["mode"] == "real"
