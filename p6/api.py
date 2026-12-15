"""Minimal HTTP API skeleton for P6 integration.

The server uses only the Python standard library. It serves the P6 API and the
existing static frontend from one port, so the demo can be started with a
single command without installing npm dependencies.
"""

from __future__ import annotations

import json
import mimetypes
import os
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from errno import EADDRINUSE
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from orchestrator.core.errors import OrchestratorError
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus
from orchestrator.sandbox.ai_client import AIClient, AIConfig
from orchestrator.sandbox.exceptions import SandboxError

from .final_cases import CASES, spec_for
from .final_workflow import FinalWorkflow, append_task, build_spec, plan_for, preview
from .idea_discussion import IdeaDiscussions
from .ingest import ingest_demo
from .store import P6Store
from .studio_reviews import StudioReviews
from .intake_parser import parse_brief
from .workflow_trials import WorkflowTrials

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_ROOT = PROJECT_ROOT / "frontend"
DEFAULT_PORT = 3000


def _json(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")


def _event_dict(event: Any) -> dict[str, Any]:
    return {
        "event_id": event.event_id,
        "run_id": event.run_id,
        "sequence": event.sequence,
        "event_type": event.event_type.value
        if hasattr(event.event_type, "value")
        else str(event.event_type),
        "timestamp": event.timestamp,
        "task_id": event.task_id,
        "payload": event.payload,
        "state": event.state,
        "evidence_refs": list(event.evidence_refs),
        "operator": event.operator,
        "operation_result": event.operation_result,
    }


def make_handler(store: P6Store) -> type[BaseHTTPRequestHandler]:
    studio_reviews = StudioReviews(store.db_path)
    workflow_trials = WorkflowTrials(store.db_path)
    final = FinalWorkflow(workflow_trials)
    discussions = IdeaDiscussions(workflow_trials)
    class P6Handler(BaseHTTPRequestHandler):
        server_version = "P6Skeleton/0.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            if os.environ.get("P6_API_VERBOSE"):
                super().log_message(fmt, *args)

        # --- helpers -------------------------------------------------------

        def _send_json(self, status: int, payload: Any) -> None:
            body = _json(payload)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_error(self, status: int, message: str) -> None:
            self._send_json(status, {"ok": False, "error": message})

        def _authorized(self, query: dict[str, list[str]]) -> bool:
            expected = os.environ.get("P6_API_TOKEN", "").strip()
            if not expected:
                return True
            header = self.headers.get("Authorization", "")
            token = header[7:] if header.lower().startswith("bearer ") else ""
            if not token:
                token = query.get("token", [""])[0]
            return token == expected

        def _query(self) -> dict[str, list[str]]:
            return parse_qs(urlparse(self.path).query, keep_blank_values=True)

        def _run_id(self, query: dict[str, list[str]]) -> str | None:
            specified = query.get("run_id", [None])[0]
            if specified:
                return specified
            runs = store.list_runs()
            return runs[0]["run_id"] if runs else None

        def _body_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if not 0 <= length <= 2_000_000:
                raise ValueError("请求体过大")
            raw = self.rfile.read(length) if length else b"{}"
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ValueError("请求体不是合法 JSON") from exc
            if not isinstance(value, dict):
                raise ValueError("请求体必须是 JSON 对象")
            return value

        def _serve_static(self, path: str) -> None:
            relative = unquote(path).lstrip("/") or "workbench.html"
            if relative == "index.html":
                relative = "workbench.html"
            candidate = (FRONTEND_ROOT / relative).resolve()
            root = FRONTEND_ROOT.resolve()
            if root not in candidate.parents and candidate != root:
                self._send_error(403, "禁止访问前端目录之外的文件")
                return
            if not candidate.is_file():
                self._send_error(404, "前端文件不存在")
                return
            content = candidate.read_bytes()
            mime, _ = mimetypes.guess_type(str(candidate))
            if candidate.suffix.lower() in {".js", ".mjs"}:
                mime = "text/javascript; charset=utf-8"
            self.send_response(200)
            self.send_header(
                "Content-Type", mime or "application/octet-stream; charset=utf-8"
            )
            self.send_header("Content-Length", str(len(content)))
            if candidate.suffix.lower() in {".html", ".css", ".js", ".mjs"}:
                self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(content)

        def _stream_events(self, run_id: str, since: int) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            self.wfile.write(
                _json({"event": "connected", "run_id": run_id, "since": since})
                + b"\n\n"
            )
            self.wfile.flush()
            try:
                for _ in range(120):
                    events = store.list_events(run_id, since)
                    for event in events:
                        payload = _json(
                            {"event": event.event_type.value, "data": _event_dict(event)}
                        )
                        self.wfile.write(b"event: " + event.event_type.value.encode() + b"\n")
                        self.wfile.write(b"data: " + payload + b"\n\n")
                        since = max(since, event.sequence)
                    self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
                    time.sleep(1)
            except (BrokenPipeError, ConnectionResetError):
                return

        def _quality(self, run_id: str) -> dict[str, Any]:
            decisions: dict[str, str] = {}
            for event in store.list_events(run_id):
                if event.event_type.value == "NODE_FINISHED" and event.task_id:
                    decisions[event.task_id] = str(event.payload.get("decision", ""))
            passed = bool(decisions) and all(
                str(value).upper() == "PASS" for value in decisions.values()
            )
            return {
                "run_id": run_id,
                "status": "PASS" if passed else "REVIEW",
                "decisions": decisions,
            }

        def _trace_matrix(self, run_id: str) -> list[dict[str, Any]]:
            decisions = self._quality(run_id)["decisions"]
            return [
                {
                    "node_id": item["node_id"],
                    "attempt_no": item["attempt_no"],
                    "reference": item["reference"],
                    "decision": decisions.get(item["node_id"], ""),
                }
                for item in store.list_artifacts(run_id)
            ]

        def _error_snapshot(self, run_id: str) -> list[dict[str, Any]]:
            keywords = ("FAILED", "REWORK", "CANCELLED", "RETRY", "MANUAL")
            return [
                _event_dict(event)
                for event in store.list_events(run_id)
                if any(word in event.event_type.value for word in keywords)
                or (event.operation_result or "").upper() in {"FAILED", "REJECTED"}
            ]

        def _mermaid(self, run_id: str) -> str:
            snapshot = store.get_snapshot(run_id) or {}
            graph_data = snapshot.get("graph")
            if not graph_data:
                return ""
            tasks = tuple(
                TaskNode(
                    task_id=item["task_id"],
                    title=item.get("title", ""),
                    role=item.get("role", ""),
                    status=TaskStatus(item.get("status", "PLANNED")),
                    dependencies=tuple(item.get("dependencies", ())),
                    priority=int(item.get("priority", 100)),
                    deliverable=item.get("deliverable", ""),
                    skip_condition=item.get("skip_condition", ""),
                )
                for item in graph_data.get("tasks", [])
            )
            graph = TaskGraph(
                graph_id=graph_data.get("graph_id", ""),
                version=graph_data.get("version", ""),
                tasks=tasks,
            )
            return graph.to_mermaid()

        # --- routes --------------------------------------------------------

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = self._query()

            if path == "/api/health":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "service": "p6-skeleton",
                        "version": "0.1.0",
                        "db": str(store.db_path),
                        "counts": store.counts(),
                    },
                )
                return

            if not self._authorized(query):
                self._send_error(401, "Missing or invalid P6 token")
                return

            if path == "/api/final/cases":
                self._send_json(200, {"cases": [{"id": key, "name": item[0], "spec": spec_for(key)}
                                                for key, item in CASES.items()]})
                return
            if path == "/api/final/discussion-settings":
                config = studio_reviews.configuration()
                self._send_json(200, {"online_available": config["configured"], "model": config["model"]})
                return
            if path.startswith("/api/final/discussions/"):
                try:
                    if path.endswith("/draft"):
                        self._send_json(200, discussions.get_draft(path.split("/")[-2]))
                    else:
                        self._send_json(200, discussions.get(path.rsplit("/", 1)[-1]))
                except KeyError:
                    self._send_error(404, "讨论不存在")
                return
            if path == "/api/final/discussions":
                self._send_json(200, {"projects": discussions.list_projects()})
                return
            if path == "/api/final/runs":
                self._send_json(200, {"runs": final.list()})
                return
            if path == "/api/final/compare":
                try:
                    comparison = final.compare(query.get("baseline", [""])[0], query.get("candidate", [""])[0])
                    self._send_json(200, comparison)
                except KeyError:
                    self._send_error(404, "运行不存在")
                except ValueError as exc:
                    self._send_error(422, str(exc))
                return
            if path.startswith("/api/final/runs/") and path.endswith("/delivery"):
                run_id = path.split("/")[-2]
                try:
                    payload = final.delivery(run_id)
                except KeyError:
                    self._send_error(404, "运行不存在")
                    return
                except ValueError as exc:
                    self._send_error(409, str(exc))
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", 'attachment; filename="taskflow-delivery.zip"')
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(payload)
                return
            if path.startswith("/api/final/runs/"):
                try:
                    self._send_json(200, final.get(path.rsplit("/", 1)[-1]))
                except KeyError:
                    self._send_error(404, "运行不存在")
                return

            if path == "/api/studio/workflow-versions":
                self._send_json(200, {"ok": True, "versions": workflow_trials.versions()})
                return
            if path == "/api/studio/workflow-trials":
                self._send_json(200, {"ok": True, "trials": workflow_trials.trials()})
                return
            if path.startswith("/api/studio/workflow-trials/"):
                try:
                    record = workflow_trials.get(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    self._send_error(404, str(exc))
                    return
                self._send_json(200, {"ok": True, "trial": record})
                return
            if path == "/api/studio/model":
                self._send_json(200, {"ok": True, **studio_reviews.configuration()})
                return
            if path == "/api/studio/reviews":
                self._send_json(200, {"ok": True, "reviews": studio_reviews.list()})
                return
            if path.startswith("/api/studio/reviews/"):
                try:
                    record = studio_reviews.get(path.rsplit("/", 1)[-1])
                except KeyError:
                    self._send_error(404, "Review not found")
                    return
                self._send_json(200, {"ok": True, "review": record})
                return
            run_id = self._run_id(query)

            if path == "/api/runs":
                self._send_json(200, {"ok": True, "runs": store.list_runs()})
                return

            if path.startswith("/api/runs/"):
                target = unquote(path.rsplit("/", 1)[-1])
                run = store.get_run(target)
                if run is None:
                    self._send_error(404, f"找不到运行：{target}")
                    return
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "run": {
                            "run_id": run.run_id,
                            "graph_id": run.graph_id,
                            "graph_version": run.graph_version,
                            "status": run.status.value,
                            "created_at": run.created_at,
                            "finished_at": run.finished_at,
                            "template_id": run.template_id,
                            "template_version": run.template_version,
                            "spec_id": run.spec_id,
                            "spec_version": run.spec_version,
                        },
                        "nodes": [
                            {
                                "task_id": node.task_id,
                                "attempt_no": node.attempt_no,
                                "outcome": node.outcome.value if node.outcome else None,
                                "result": node.result,
                                "error": node.error,
                            }
                            for node in run.node_runs
                        ],
                        "events": [_event_dict(e) for e in store.list_events(target)],
                        "artifacts": store.list_artifacts(target),
                        "interventions": store.list_interventions(target),
                        "evidence": store.list_evidence(target),
                        "summary": store.get_run_summary(target),
                    },
                )
                return

            if path == "/api/events":
                if not run_id:
                    self._send_error(404, "尚无运行记录")
                    return
                if query.get("stream", ["0"])[0] == "1" or "text/event-stream" in self.headers.get(
                    "Accept", ""
                ):
                    since = int(query.get("since", ["0"])[0] or 0)
                    self._stream_events(run_id, since)
                    return
                since = int(query.get("since", ["0"])[0] or 0)
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "run_id": run_id,
                        "events": [_event_dict(e) for e in store.list_events(run_id, since)],
                    },
                )
                return

            if path == "/api/task-graph":
                snapshot = store.get_snapshot(run_id or "") or {}
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "run_id": run_id,
                        "graph": snapshot.get("graph", {}),
                        "versions": snapshot.get("versions", {}),
                    },
                )
                return

            if path == "/api/run-record":
                run = store.get_run(run_id or "") if run_id else None
                self._send_json(200, {"ok": True, "run": run})
                return

            if path == "/api/node-records":
                nodes = store.list_node_runs(run_id or "") if run_id else ()
                self._send_json(200, {"ok": True, "nodes": list(nodes)})
                return

            if path == "/api/mermaid-source":
                source = self._mermaid(run_id or "")
                self._send_json(
                    200, {"ok": True, "run_id": run_id, "source": source}
                )
                return

            if path == "/api/quality-result":
                self._send_json(200, {"ok": True, **self._quality(run_id or "")})
                return

            if path == "/api/quality-trace-matrix":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "run_id": run_id,
                        "matrix": self._trace_matrix(run_id or ""),
                    },
                )
                return

            if path == "/api/error-snapshot":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "run_id": run_id,
                        "events": self._error_snapshot(run_id or ""),
                    },
                )
                return

            if path == "/api/artifacts":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "run_id": run_id,
                        "artifacts": store.list_artifacts(run_id or ""),
                    },
                )
                return

            if path == "/api/evidence/search":
                term = query.get("q", [""])[0]
                self._send_json(
                    200,
                    {"ok": True, "query": term, "results": store.search_evidence(term)},
                )
                return

            if path == "/api/doctor":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "db": str(store.db_path),
                        "counts": store.counts(),
                        "frontend": str(FRONTEND_ROOT),
                    },
                )
                return

            if path.startswith("/api/"):
                self._send_error(404, "未知 API 路径")
                return

            self._serve_static(path)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = self._query()

            if path == "/api/health":
                self._send_json(200, {"ok": True})
                return

            if not self._authorized(query):
                self._send_error(401, "Missing or invalid P6 token")
                return

            try:
                body = self._body_json()
            except ValueError as exc:
                self._send_error(400, str(exc))
                return

            if path.startswith("/api/final/"):
                origin = self.headers.get("Origin")
                if origin and urlparse(origin).netloc != self.headers.get("Host"):
                    self._send_error(403, "Cross-origin request denied")
                    return
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    self._send_error(415, "JSON required")
                    return
                try:
                    routes = {
                        "/api/final/discussions": lambda: discussions.start(body),
                        "/api/final/intake": lambda: build_spec(body),
                        "/api/final/intake/parse": lambda: parse_brief(body.get("text")),
                        "/api/final/plan": lambda: plan_for(body),
                        "/api/final/preview": lambda: preview(body.get("graph")),
                        "/api/final/tasks": lambda: append_task(body),
                        "/api/final/freeze": lambda: final.freeze(body.get("graph")),
                        "/api/final/runs": lambda: final.create(body.get("version_id"), body.get("fixture", "normal")),
                    }
                    if path in routes:
                        status = 202 if path == "/api/final/discussions" else 201 if path == "/api/final/runs" else 200
                        self._send_json(status, routes[path]())
                    elif path == "/api/final/model-check":
                        config = AIConfig.from_env()
                        if not config.api_key:
                            raise ValueError("后端尚未配置 LLM_API_KEY")
                        if (urlparse(config.base_url).hostname == "api.deepseek.com"
                                and config.model in {"deepseek-chat", "deepseek-reasoner"}):
                            raise ValueError("当前 DeepSeek 模型名已停用。请将 .env 的 LLM_MODEL 改为 deepseek-flash。")
                        try:
                            _, result = AIClient(config=config).call_json(
                                "pm", "只返回 JSON 对象 {\"ok\": true}。", timeout_s=15,
                            )
                        except SandboxError as exc:
                            status = exc.details.get("status_code")
                            hints = {400: "请求格式不受 API 支持", 401: "服务商拒绝了 API 密钥",
                                     402: "账户余额或调用额度不足", 403: "服务商拒绝访问",
                                     404: "模型或接口地址不存在", 422: "模型或请求参数不可用",
                                     429: "请求达到服务商限流"}
                            if type(status) is int:
                                message = f"服务商返回 HTTP {status}。{hints.get(status, '请检查服务商状态或接口配置')}。"
                            elif exc.code == "AGENT_TIMEOUT":
                                message = "未收到服务商 HTTP 响应，请检查本机网络、代理或请求超时。"
                            else:
                                message = "模型响应格式无法解析，请核对 OpenAI 兼容地址和模型名。"
                            self._send_error(502, message)
                            return
                        if result.get("ok") is not True:
                            self._send_error(502, "模型可以响应，但返回格式未通过检查。")
                            return
                        self._send_json(200, {"ok": True, "model": config.model})
                    elif path.startswith("/api/final/discussions/") and path.endswith("/approve"):
                        self._send_json(200, discussions.approve(path.split("/")[-2], body))
                    elif path.startswith("/api/final/discussions/") and path.endswith("/revise"):
                        self._send_json(202, discussions.revise(path.split("/")[-2], body))
                    elif path.startswith("/api/final/discussions/") and path.endswith("/retry"):
                        self._send_json(202, discussions.retry(path.split("/")[-2]))
                    elif path.startswith("/api/final/discussions/") and path.endswith("/confirm-design"):
                        self._send_json(200, discussions.confirm_design(path.split("/")[-2], body))
                    elif path.startswith("/api/final/discussions/") and path.endswith("/draft"):
                        graph = body.get("graph")
                        if not isinstance(graph, dict):
                            raise ValueError("缺少任务图")
                        checked = preview(graph)
                        self._send_json(200, discussions.save_draft(path.split("/")[-2], graph, checked,
                                                                    body.get("revision")))
                    elif path.startswith("/api/final/runs/") and path.endswith("/action"):
                        self._send_json(200, final.action(path.split("/")[-2], body))
                    elif path.startswith("/api/final/runs/") and path.endswith("/rework"):
                        self._send_json(200, final.rework(path.split("/")[-2], body))
                    elif path.startswith("/api/final/runs/") and path.endswith("/rollback"):
                        self._send_json(200, final.rollback(path.split("/")[-2], body))
                    elif path.startswith("/api/final/runs/") and path.endswith("/review-issue"):
                        self._send_json(200, final.review_issue(path.split("/")[-2], body))
                    else:
                        self._send_error(404, "未知工作台接口")
                except KeyError:
                    self._send_error(404, "记录不存在")
                except ValueError as exc:
                    self._send_error(422, str(exc))
                except OrchestratorError as exc:
                    self._send_json(exc.http_status, {"error": str(exc), "code": exc.code, "details": exc.details})
                except SandboxError as exc:
                    self._send_json(502, {"error": "模型未能完成本次请求，请检查模型连接后重试", "code": exc.code})
                return

            if path.startswith("/api/studio/"):
                origin = self.headers.get("Origin")
                if origin and urlparse(origin).netloc != self.headers.get("Host"):
                    self._send_error(403, "Cross-origin request denied")
                    return
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    self._send_error(415, "JSON required")
                    return
                try:
                    if path == "/api/studio/workflow-versions":
                        record = workflow_trials.freeze(body.get("graph"))
                        self._send_json(200, {"ok": True, "version": record})
                        return
                    if path == "/api/studio/workflow-trials":
                        record = workflow_trials.create_trial(body.get("version_id"), body.get("fixture", "healthy"))
                        self._send_json(201, {"ok": True, "trial": record})
                        return
                    if path.startswith("/api/studio/workflow-trials/") and path.endswith("/node-review"):
                        trial_id = path.split("/")[-2]
                        payload, context = workflow_trials.review_input(trial_id, body.get("node_id"))
                        review = studio_reviews.review(payload, workflow_node=context)
                        record = workflow_trials.attach_review(trial_id, context["node_id"], review)
                        self._send_json(200, {"ok": True, "trial": record})
                        return
                    if path.startswith("/api/studio/workflow-trials/") and path.endswith("/action"):
                        record = workflow_trials.act(path.split("/")[-2], body.get("action"), body.get("expected_seq"), body.get("fixture"))
                        self._send_json(200, {"ok": True, "trial": record})
                        return
                    if path == "/api/studio/review":
                        self._send_json(200, {"ok": True, "review": studio_reviews.review(body)})
                        return
                    if path.startswith("/api/studio/reviews/") and path.endswith("/decision"):
                        rid = path.split("/")[-2]
                        record = studio_reviews.decide(rid, body.get("decision"), body.get("comment", ""))
                        self._send_json(200, {"ok": True, "review": record})
                        return
                except ValueError as exc:
                    self._send_error(422, str(exc))
                    return
                self._send_error(404, "Unknown studio route")
                return
            if path == "/api/runs/ingest":
                try:
                    summary = ingest_demo(store)
                except Exception as exc:  # pragma: no cover - demo failure path
                    self._send_error(500, f"摄入 demo 失败：{exc}")
                    return
                self._send_json(200, {"ok": True, "summary": summary})
                return

            if path == "/api/interventions":
                intervention_id = str(body.get("intervention_id") or "")
                run_id = str(body.get("run_id") or "")
                if not intervention_id or not run_id:
                    self._send_error(422, "intervention_id 与 run_id 必填")
                    return
                store.record_intervention(
                    intervention_id=intervention_id,
                    run_id=run_id,
                    task_id=body.get("task_id"),
                    kind=str(body.get("kind") or "approval"),
                    status=str(body.get("status") or "open"),
                    operator=body.get("operator"),
                    decision=body.get("decision"),
                    comment=body.get("comment"),
                )
                self._send_json(200, {"ok": True, "intervention_id": intervention_id})
                return

            if path == "/api/evidence":
                run_id = str(body.get("run_id") or "")
                reference = str(body.get("reference") or "")
                if not run_id or not reference:
                    self._send_error(422, "run_id 与 reference 必填")
                    return
                evidence_id = store.add_evidence(
                    run_id=run_id,
                    evidence_type=str(body.get("evidence_type") or "manual"),
                    reference=reference,
                    summary=str(body.get("summary") or ""),
                )
                self._send_json(200, {"ok": True, "id": evidence_id})
                return

            self._send_error(404, "未知 API 路径")

    return P6Handler


def serve(
    store: P6Store,
    *,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    open_browser: bool = False,
    portable: bool = False,
) -> None:
    handler = make_handler(store)
    try:
        server = ThreadingHTTPServer((host, port), handler)
    except OSError as exc:
        if not portable or (exc.errno != EADDRINUSE and getattr(exc, "winerror", None) != 10048):
            raise
        server = ThreadingHTTPServer((host, 0), handler)
    url = f"http://{host}:{server.server_port}/"
    token = os.environ.get("P6_API_TOKEN", "").strip()
    if token:
        url += f"?token={token}"
    print(f"Taskflow workbench listening on {url}", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
