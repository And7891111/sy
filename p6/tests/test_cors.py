"""受控跨域与预检请求的回归测试（供公网静态前端接入后端）。"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import orchestrator.sandbox.ai_client as ai_client
from p6.api import make_handler
from p6.store import P6Store


def _start(tmp_path, monkeypatch, token=""):
    monkeypatch.delenv("P6_API_TOKEN", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setattr(ai_client, "_load_dotenv", lambda *a, **k: {})
    if token:
        monkeypatch.setenv("P6_API_TOKEN", token)
    store = P6Store(tmp_path / "cors.sqlite3")
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return store, server, thread, f"http://127.0.0.1:{server.server_port}"


def _stop(store, server, thread):
    server.shutdown()
    server.server_close()
    thread.join(timeout=5)
    store.close()


def _request(url, method="GET", data=None, headers=None):
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=raw, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, dict(response.headers), response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode("utf-8")


def test_options_preflight_and_get_return_cors_headers(tmp_path, monkeypatch):
    store, server, thread, base = _start(tmp_path, monkeypatch)
    try:
        origin = "https://example.vercel.app"
        status, headers, _ = _request(
            base + "/api/studio/intake/parse", "OPTIONS",
            headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
        )
        assert status == 204
        assert headers.get("Access-Control-Allow-Origin") == origin
        assert "POST" in headers.get("Access-Control-Allow-Methods", "")
        assert "Authorization" in headers.get("Access-Control-Allow-Headers", "")

        status, headers, body = _request(base + "/api/health", headers={"Origin": origin})
        assert status == 200
        assert headers.get("Access-Control-Allow-Origin") == origin
        assert json.loads(body)["ok"] is True
    finally:
        _stop(store, server, thread)


GRAPH = {"graph_id": "cors-test", "name": "跨域测试", "tasks": [
    {"task_id": "A", "title": "需求", "role": "requirement", "deliverable": "需求说明", "dependencies": []},
]}


def test_cross_origin_studio_post_requires_token(tmp_path, monkeypatch):
    store, server, thread, base = _start(tmp_path, monkeypatch)
    try:
        status, _, body = _request(
            base + "/api/studio/workflow-versions", "POST",
            data={"graph": GRAPH},
            headers={"Origin": "https://example.vercel.app", "Content-Type": "application/json"},
        )
        assert status == 403
        assert "Cross-origin" in body
    finally:
        _stop(store, server, thread)


def test_cross_origin_studio_post_allowed_with_token(tmp_path, monkeypatch):
    store, server, thread, base = _start(tmp_path, monkeypatch, token="secret-token")
    try:
        origin = "https://example.vercel.app"
        headers = {"Origin": origin, "Content-Type": "application/json"}
        status, _, _ = _request(base + "/api/studio/workflow-versions", "POST", data={"graph": GRAPH}, headers=headers)
        assert status == 401

        status, resp_headers, body = _request(
            base + "/api/studio/workflow-versions", "POST",
            data={"graph": GRAPH},
            headers={**headers, "Authorization": "Bearer secret-token"},
        )
        assert status == 200
        assert resp_headers.get("Access-Control-Allow-Origin") == origin
        assert json.loads(body)["version"]["digest"]
    finally:
        _stop(store, server, thread)
