"""Minimal HTTP API skeleton for P6 integration.

The server uses only the Python standard library. It serves the P6 API and the
existing static frontend from one port, so the demo can be started with a
single command without installing npm dependencies.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse


from .asr import transcribe_audio
from .delivery_builder import build_deliverable, read_deliverable, list_versions, rollback_deliverable
from .delivery_runner import start as start_deliverable
from .delivery_runner import status as deliverable_status
from .delivery_runner import stop as stop_deliverable
from .idea_discussion import IdeaDiscussions
from .final_cases import CASES, spec_for
from .final_workflow import build_spec as final_build_spec, preview as final_preview
from .final_workflow import generate_spec_from_brief as final_generate_spec
from .ingest import ingest_demo
from .intake_parser import configuration as intake_configuration
from .intake_parser import parse_brief
from .store import P6Store
from .studio_reviews import StudioReviews
from .workflow_trials import WorkflowTrials, render_trial_log

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FRONTEND_ROOT = PROJECT_ROOT / "frontend"
DELIVERABLES_ROOT = PROJECT_ROOT / "artifacts" / "deliverables"
RUNTIME_MODEL_STATUS: dict[str, Any] = {
    "available": False,
    "mode": "local-rule",
    "reason": "尚未探测",
}


def _auto_enable_dev_agent() -> None:
    """未显式设置 P6_DEV_AGENT 时，按项目 .env 的模型配置自动开启真实开发 Agent。

    设置 ``P6_DEV_AGENT=0`` 或 ``P6_DEV_AGENT_AUTO=0`` 可关闭自动启用；
    真实模型探测失败时仍由 probe_dev_agent 自动降级到本地规则。
    """
    if os.environ.get("P6_DEV_AGENT") is not None:
        return
    if os.environ.get("P6_DEV_AGENT_AUTO", "1").strip() == "0":
        return
    try:
        from orchestrator.sandbox.ai_client import AIClient, _load_dotenv

        file_env = _load_dotenv(PROJECT_ROOT / ".env")
        if file_env.get("P6_DEV_AGENT") in ("0", "false", "False"):
            return
        if AIClient().mode == "real":
            os.environ["P6_DEV_AGENT"] = "1"
    except Exception:
        pass


def probe_dev_agent() -> dict[str, Any]:
    """启动时探测模型网关；不可用时自动切到本地规则补跑。"""
    global RUNTIME_MODEL_STATUS
    _auto_enable_dev_agent()
    status: dict[str, Any] = {"available": False, "mode": "local-rule", "reason": ""}
    if os.environ.get("P6_DEV_AGENT") != "1":
        status["reason"] = "未启用真实开发 Agent（P6_DEV_AGENT 未设置为 1；可设置 P6_DEV_AGENT_AUTO=0 关闭自动启用）"
    elif os.environ.get("P6_DEV_AGENT_AUTO_FALLBACK") == "0":
        status["available"] = True
        status["mode"] = "real"
        status["reason"] = "已关闭自动降级，按真实模型调用"
    else:
        try:
            from orchestrator.sandbox.ai_client import AIClient
            client = AIClient()
            if client.mode != "real":
                status["reason"] = "未配置真实模型密钥，自动使用本地规则补跑"
            else:
                client.call("developer", "请只回复 OK", timeout_s=5)
                status.update(available=True, mode="real", reason="模型网关探测通过")
        except Exception as exc:
            status["reason"] = "模型网关探测失败（" + type(exc).__name__ + "：" + str(exc)[:180] + "），自动使用本地规则补跑"
    RUNTIME_MODEL_STATUS = status
    os.environ["P6_DEV_AGENT_AVAILABLE"] = "1" if status["available"] else "0"
    return status


def _list_deliveries() -> list[dict[str, Any]]:
    """已跑通并产出前后端代码的试运行，按 manifest.json 汇总。"""
    if not DELIVERABLES_ROOT.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for manifest in sorted(DELIVERABLES_ROOT.glob("*/manifest.json")):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        folder = manifest.parent
        items.append({
            "trial_id": data.get("trial_id") or folder.name,
            "project": data.get("project") or folder.name,
            "mode": data.get("mode"),
            "files": data.get("files") or [],
            "run": data.get("run"),
            "url": data.get("url"),
            "port": data.get("port"),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(manifest.stat().st_mtime)),
        })
    return items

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
    discussions = IdeaDiscussions(workflow_trials)
    class P6Handler(BaseHTTPRequestHandler):
        server_version = "P6Skeleton/0.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            if os.environ.get("P6_API_VERBOSE"):
                super().log_message(fmt, *args)

        # --- helpers -------------------------------------------------------

        def _cors_headers(self) -> None:
            origin = self.headers.get("Origin", "")
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            else:
                self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self._cors_headers()
            self.send_header("Access-Control-Max-Age", "86400")
            self.end_headers()

        def _send_json(self, status: int, payload: Any) -> None:
            body = _json(payload)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self._cors_headers()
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
            raw = self.rfile.read(length) if length else b"{}"
            try:
                value = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ValueError("请求体不是合法 JSON") from exc
            if not isinstance(value, dict):
                raise ValueError("请求体必须是 JSON 对象")
            return value

        def _serve_static(self, path: str) -> None:
            relative = unquote(path).lstrip("/") or "index.html"
            candidate = (FRONTEND_ROOT / relative).resolve()
            root = FRONTEND_ROOT.resolve()
            if root not in candidate.parents and candidate != root:
                self._send_error(403, "禁止访问前端目录之外的文件")
                return
            if not candidate.is_file():
                candidate = FRONTEND_ROOT / "index.html"
            if not candidate.is_file():
                self._send_error(404, "前端文件不存在")
                return
            content = candidate.read_bytes()
            mime, _ = mimetypes.guess_type(str(candidate))
            self.send_response(200)
            self.send_header(
                "Content-Type", mime or "application/octet-stream; charset=utf-8"
            )
            self.send_header("Content-Length", str(len(content)))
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

            # --- Agent 讨论生成规格（从 Submission 移植） ---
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

            if path == "/api/deliveries":
                self._send_json(200, {"deliveries": _list_deliveries()})
                return
            if path.startswith("/api/deliveries/") and path.endswith("/open-folder"):
                trial_id = unquote(path[len("/api/deliveries/"):-len("/open-folder")])
                root = (DELIVERABLES_ROOT / trial_id).resolve()
                if not root.is_dir() or DELIVERABLES_ROOT.resolve() not in root.parents:
                    self._send_error(404, "交付目录不存在")
                    return
                try:
                    if sys.platform == "win32":
                        os.startfile(str(root))  # type: ignore[attr-defined]
                    elif sys.platform == "darwin":
                        subprocess.Popen(["open", str(root)])
                    else:
                        subprocess.Popen(["xdg-open", str(root)])
                except Exception as exc:
                    self._send_error(500, f"打开文件夹失败：{exc}")
                    return
                self._send_json(200, {"ok": True, "path": str(root)})
                return

            if path == "/api/specs/confirm":
                self._send_json(200, {"ok": True, "specs": store.list_specs()})
                return
            if path.startswith("/api/specs/"):
                spec_id = unquote(path[len("/api/specs/") :])
                spec = store.get_spec(spec_id)
                if spec is None:
                    self._send_error(404, "规格确认记录不存在")
                    return
                self._send_json(200, {"ok": True, "spec": spec})
                return

            if path == "/api/studio/intake/config":
                self._send_json(200, {"ok": True, **intake_configuration()})
                return
            if path == "/api/studio/workflow-versions":
                self._send_json(200, {"ok": True, "versions": workflow_trials.versions()})
                return
            if path == "/api/studio/workflow-trials":
                self._send_json(200, {"ok": True, "trials": workflow_trials.trials()})
                return
            if path.startswith("/api/studio/workflow-trials/") and path.endswith("/deliverable/versions"):
                trial_id = path.split("/")[-3]
                try:
                    workflow_trials.get(trial_id)
                except ValueError as exc:
                    self._send_error(404, str(exc))
                    return
                self._send_json(200, {"ok": True, "versions": list_versions(trial_id)})
                return
            if path.startswith("/api/studio/workflow-trials/") and path.endswith("/deliverable"):
                trial_id = path.split("/")[-2]
                try:
                    workflow_trials.get(trial_id)
                except ValueError as exc:
                    self._send_error(404, str(exc))
                    return
                delivery = read_deliverable(trial_id)
                if delivery is None:
                    self._send_error(404, "尚未生成交付物")
                    return
                self._send_json(200, {"ok": True, "deliverable": delivery})
                return
            if path.startswith("/api/studio/workflow-trials/") and path.endswith("/deliverable/run"):
                trial_id = path.split("/")[-3]
                try:
                    self._send_json(200, deliverable_status(trial_id))
                except ValueError as exc:
                    self._send_error(404, str(exc))
                return
            if path.startswith("/api/studio/workflow-trials/") and "/artifacts/" in path:
                trial_id, task_id = path.split("/artifacts/", 1)
                trial_id = trial_id.rsplit("/", 1)[-1]
                try:
                    record = workflow_trials.get(trial_id)
                except ValueError as exc:
                    self._send_error(404, str(exc))
                    return
                node = record["nodes"].get(task_id, {})
                implementation = node.get("implementation")
                if not implementation:
                    self._send_error(404, "该节点没有生成产物")
                    return
                from pathlib import Path

                root = (PROJECT_ROOT / implementation["workspace"]).resolve()
                files = []
                for item in implementation["files"]:
                    candidate = (root / item["path"]).resolve()
                    if root not in candidate.parents or not candidate.is_file():
                        continue
                    files.append({
                        "path": item["path"],
                        "rationale": item.get("rationale", ""),
                        "content": candidate.read_text(encoding="utf-8"),
                    })
                self._send_json(200, {"ok": True, "files": files,
                                      "notes": implementation.get("notes", ""),
                                      "mode": implementation.get("mode", "")})
                return
            if path.startswith("/api/studio/workflow-trials/") and path.endswith("/log"):
                trial_id = path[len("/api/studio/workflow-trials/"):-len("/log")]
                try:
                    record = workflow_trials.get(trial_id)
                except ValueError as exc:
                    self._send_error(404, str(exc))
                    return
                self._send_json(200, {"ok": True, "trial_id": trial_id,
                                      "log": render_trial_log(record)})
                return
            if path.startswith("/api/studio/workflow-trials/"):
                try:
                    record = workflow_trials.get(path.rsplit("/", 1)[-1])
                except ValueError as exc:
                    self._send_error(404, str(exc))
                    return
                self._send_json(200, {"ok": True, "trial": record})
                return
            if path == "/api/studio/runtime-mode":
                self._send_json(200, {"ok": True, **RUNTIME_MODEL_STATUS})
                return
            if path == "/api/studio/model":
                self._send_json(200, {"ok": True, **studio_reviews.configuration(),
                                      "runtime_mode": RUNTIME_MODEL_STATUS})
                return
            if path == "/api/studio/reviews":
                self._send_json(200, {"ok": True, "reviews": studio_reviews.list()})
                return
            if path == "/api/studio/reviews/convergence":
                project = (query.get("project_name") or [""])[0]
                self._send_json(200, {"ok": True, **studio_reviews.convergence(project)})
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

            if path == "/api/node-records":
                nodes = store.list_node_runs(run_id or "") if run_id else ()
                self._send_json(200, {"ok": True, "nodes": list(nodes)})
                return

            if path == "/api/evidence/search":
                term = query.get("q", [""])[0]
                self._send_json(
                    200,
                    {"ok": True, "query": term, "results": store.search_evidence(term)},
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

            # --- 本地离线语音转写（faster-whisper，不依赖浏览器语音服务） ---
            if path == "/api/transcribe":
                audio = body.get("audio")
                if not isinstance(audio, str) or not audio.strip():
                    self._send_error(400, "缺少音频数据，请重新录音")
                    return
                try:
                    raw = base64.b64decode(audio.split(",", 1)[-1], validate=True)
                except Exception:
                    self._send_error(400, "音频编码无效")
                    return
                try:
                    result = transcribe_audio(raw, str(body.get("filename") or "voice.webm"))
                except (ValueError, RuntimeError) as exc:
                    self._send_error(422, str(exc))
                    return
                except Exception as exc:
                    self._send_error(500, f"语音识别失败：{type(exc).__name__}: {str(exc)[:180]}")
                    return
                self._send_json(200, {"ok": True, **result})
                return

            # --- Agent 讨论生成规格 POST（从 Submission 移植） ---
            if path == "/api/final/discussions":
                self._send_json(202, discussions.start(body))
                return
            if path == "/api/final/intake":
                self._send_json(200, final_build_spec(body))
                return
            if path == "/api/specs/generate":
                try:
                    generated = final_generate_spec(body.get("brief"))
                except ValueError as exc:
                    self._send_error(422, str(exc))
                    return
                self._send_json(200, {"ok": True, **generated})
                return
            if path == "/api/final/intake/parse":
                self._send_json(200, parse_brief(body.get("text")))
                return
            if path.startswith("/api/final/discussions/") and path.endswith("/approve"):
                self._send_json(200, discussions.approve(path.split("/")[-2], body))
                return
            if path.startswith("/api/final/discussions/") and path.endswith("/revise"):
                self._send_json(202, discussions.revise(path.split("/")[-2], body))
                return
            if path.startswith("/api/final/discussions/") and path.endswith("/retry"):
                self._send_json(202, discussions.retry(path.split("/")[-2]))
                return
            if path.startswith("/api/final/discussions/") and path.endswith("/confirm-design"):
                try:
                    self._send_json(200, discussions.confirm_design(path.split("/")[-2], body))
                except ValueError as exc:
                    self._send_error(422, str(exc))
                return
            if path.startswith("/api/final/discussions/") and path.endswith("/draft"):
                graph = body.get("graph")
                if not isinstance(graph, dict):
                    raise ValueError("缺少任务图")
                checked = final_preview(graph)
                self._send_json(200, discussions.save_draft(path.split("/")[-2], graph, checked, body.get("revision")))
                return

            if path == "/api/specs/confirm":
                spec_id = str(body.get("spec_id") or "").strip()
                if not spec_id:
                    self._send_error(422, "spec_id 必填")
                    return
                record = store.confirm_spec(
                    spec_id=spec_id,
                    task_id=body.get("task_id"),
                    title=str(body.get("title") or ""),
                    confirmed_at=body.get("confirmed_at"),
                    stages=body.get("stages"),
                    requirement_baseline=body.get("requirement_baseline"),
                )
                self._send_json(200, {"ok": True, **record})
                return

            if path.startswith("/api/studio/"):
                origin = self.headers.get("Origin")
                if origin and urlparse(origin).netloc != self.headers.get("Host"):
                    expected = os.environ.get("P6_API_TOKEN", "").strip()
                    if not expected or not self._authorized(query):
                        self._send_error(403, "Cross-origin request denied")
                        return
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    self._send_error(415, "JSON required")
                    return
                try:
                    if path == "/api/studio/intake/parse":
                        try:
                            self._send_json(200, parse_brief(body.get("text")))
                        except ValueError as exc:
                            self._send_error(422, str(exc))
                        return
                    if path == "/api/studio/workflow-versions":
                        record = workflow_trials.freeze(body.get("graph"))
                        self._send_json(200, {"ok": True, "version": record})
                        return
                    if path == "/api/studio/workflow-trials":
                        record = workflow_trials.create_trial(body.get("version_id"), body.get("fixture", "healthy"))
                        self._send_json(201, {"ok": True, "trial": record})
                        return
                    if path.startswith("/api/studio/workflow-trials/") and path.endswith(
                            ("/deliverable/run", "/deliverable/stop")):
                        trial_id = path.split("/")[-3]
                        if os.environ.get("P6_DEV_AGENT", "").strip() != "1":
                            self._send_error(422, "请设置 P6_DEV_AGENT=1 后重启后端，再运行交付物")
                            return
                        action = path.rsplit("/", 1)[-1]
                        try:
                            if action == "run":
                                self._send_json(200, start_deliverable(trial_id))
                            else:
                                self._send_json(200, stop_deliverable(trial_id))
                        except ValueError as exc:
                            self._send_error(404, str(exc))
                        except Exception as exc:  # pragma: no cover - process failure path
                            self._send_error(500, f"运行交付物失败：{exc}")
                        return
                    if path.startswith("/api/studio/workflow-trials/") and path.endswith(
                            ("/deliverable/regenerate", "/deliverable/rollback")):
                        trial_id = path.split("/")[-3]
                        if os.environ.get("P6_DEV_AGENT", "").strip() != "1":
                            self._send_error(422, "请设置 P6_DEV_AGENT=1 后重启后端，再调整交付物")
                            return
                        action = path.rsplit("/", 1)[-1]
                        try:
                            if action == "rollback":
                                version = str(body.get("version") or "")
                                rollback_deliverable(trial_id, version)
                            else:
                                feedback = str(body.get("feedback") or "").strip()
                                if not feedback:
                                    self._send_error(422, "请填写修改意见")
                                    return
                                record = workflow_trials.get(trial_id)
                                if record.get("status") != "COMPLETED":
                                    self._send_error(422, "仅已完成的试运行可以重新生成")
                                    return
                                build_deliverable(record, feedback=feedback)
                        except ValueError as exc:
                            self._send_error(422, str(exc))
                            return
                        except Exception as exc:  # pragma: no cover
                            self._send_error(500, f"调整交付物失败：{exc}")
                            return
                        delivery = read_deliverable(trial_id) or {"ok": True, "trial_id": trial_id}
                        self._send_json(200, {"ok": True, "deliverable": delivery,
                                              "versions": list_versions(trial_id)})
                        return
                    if path.startswith("/api/studio/workflow-trials/") and path.endswith("/deliverable"):
                        trial_id = path.split("/")[-2]
                        if os.environ.get("P6_DEV_AGENT", "").strip() != "1":
                            self._send_error(422, "请设置 P6_DEV_AGENT=1 后重启后端，再生成交付物")
                            return
                        record = workflow_trials.get(trial_id)
                        if record.get("status") != "COMPLETED":
                            self._send_error(422, "仅已完成的试运行可以生成交付物")
                            return
                        try:
                            build_deliverable(record)
                        except ValueError as exc:
                            self._send_error(422, str(exc))
                            return
                        except Exception as exc:  # pragma: no cover - model/backend failure path
                            self._send_error(500, f"生成交付物失败：{exc}")
                            return
                        delivery = read_deliverable(trial_id) or {"ok": True, "trial_id": trial_id}
                        self._send_json(200, {"ok": True, "deliverable": delivery})
                        return
                    if path.startswith("/api/studio/workflow-trials/") and path.endswith("/node-review"):
                        trial_id = path.split("/")[-2]
                        payload, context = workflow_trials.review_input(trial_id, body.get("node_id"))
                        review = studio_reviews.review(payload, workflow_node=context)
                        record = workflow_trials.attach_review(trial_id, context["node_id"], review)
                        self._send_json(200, {"ok": True, "trial": record})
                        return
                    if path.startswith("/api/studio/workflow-trials/") and path.endswith("/action"):
                        record = workflow_trials.act(
                            path.split("/")[-2], body.get("action"), body.get("expected_seq"), body.get("fixture"),
                            operator=body.get("operator"), comment=body.get("comment"),
                            evidence_refs=body.get("evidence_refs"), challenge_id=body.get("challenge_id"),
                        )
                        self._send_json(200, {"ok": True, "trial": record})
                        return
                    if path == "/api/studio/review":
                        spec_id = str(body.get("spec_id") or "").strip()
                        if spec_id and store.get_spec(spec_id) is None:
                            self._send_error(409, "请先完成规格确认，再进入真实模型评审")
                            return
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
            self._send_error(404, "未知 API 路径")

    return P6Handler


def serve(
    store: P6Store,
    *,
    host: str = "127.0.0.1",
    port: int = DEFAULT_PORT,
    open_browser: bool = False,
) -> None:
    if not store.list_runs():
        ingest_demo(store)
    mode_status = probe_dev_agent()
    print("P6 开发 Agent 模式：" + mode_status["mode"] + " · " + mode_status["reason"])
    handler = make_handler(store)
    server = ThreadingHTTPServer((host, port), handler)
    url = f"http://{host}:{port}/"
    token = os.environ.get("P6_API_TOKEN", "").strip()
    if token:
        url += f"?token={token}"
    print(f"P6 skeleton listening on {url}")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
