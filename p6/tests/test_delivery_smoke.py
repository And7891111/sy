"""冒烟测试模块的回归测试：必须真启动、真打接口、真断言。"""
from pathlib import Path

import pytest

from p6.delivery_smoke import smoke_test

GOOD_APP = '''import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = {port}

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path == "/":
            body = b"<html><body><h1>OK</h1></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/config":
            self._json(200, {{"name": "demo"}})
        elif self.path == "/api/items":
            self._json(200, [{{"id": 1}}])
        else:
            self._json(404, {{"error": "not found"}})
    def do_POST(self):
        if self.path == "/api/items":
            # 必填校验生效时返回 400，冒烟应视为接口可达
            self._json(400, {{"error": "claim_note 必填"}})
        else:
            self._json(404, {{"error": "not found"}})

if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
'''

BROKEN_APP = '''import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = {port}

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        # 首页正常，但配置接口 500：静态检查看不出来，冒烟必须抓到
        if self.path == "/":
            body = b"<html><body>broken</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(500)
        self.send_header("Content-Length", "0")
        self.end_headers()

if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
'''

CRASH_APP = '''raise RuntimeError("启动时就崩溃")
'''


def _prepare(root: Path, template: str, port: int) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    app = root / "app.py"
    app.write_text(template.format(port=port), encoding="utf-8")
    return app


def _free_port() -> int:
    import socket
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_smoke_passes_for_really_running_app(tmp_path):
    port = _free_port()
    root = tmp_path / "good"
    _prepare(root, GOOD_APP, port)

    report = smoke_test(root, port)

    assert report["ok"] is True, report
    assert report["port"] == port
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["首页"]["status"] == 200
    assert by_name["配置接口"]["status"] == 200
    assert any(item["path"] == "/api/items" and item["status"] == 400
               for item in report["checks"])
    assert not (root / "runtime.json").exists(), "冒烟结束应清理 runtime.json"


def test_smoke_detects_500_on_api(tmp_path):
    port = _free_port()
    root = tmp_path / "broken"
    _prepare(root, BROKEN_APP, port)

    report = smoke_test(root, port)

    assert report["ok"] is False
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["首页"]["ok"] is True
    assert by_name["配置接口"]["ok"] is False
    assert "500" in report["error"]


def test_smoke_reports_startup_failure(tmp_path):
    port = _free_port()
    root = tmp_path / "crash"
    _prepare(root, CRASH_APP, port)

    report = smoke_test(root, port)

    assert report["ok"] is False
    assert report["stage"] == "startup"
    assert "RuntimeError" in report["log"]


def test_needs_upload_uses_brief_as_authoritative_source():
    from p6.delivery_smoke import needs_upload

    assert needs_upload("用户可上传一批图像", "api/images", "文本域") is True
    assert needs_upload("浏览商品列表并下单", "api/images", "input type=file") is False
    # 无 brief 时才从产物推断
    assert needs_upload("", "", "请选择文件上传 <input type=file>") is True


def test_smoke_rejects_fake_upload_without_file_input(tmp_path):
    port = _free_port()
    root = tmp_path / "fake-upload"
    _prepare(root, GOOD_APP, port)
    (root / "index.html").write_text("<html><body>填文件名即可</body></html>", encoding="utf-8")

    report = smoke_test(root, port, brief="用户可上传一批图像", require_upload=True)

    assert report["ok"] is False
    upload_check = next(c for c in report["checks"] if c["name"] == "上传控件")
    assert upload_check["ok"] is False
    assert "缺少文件选择" in report["upload_probe"]["error"]


REAL_UPLOAD_APP = '''import base64, json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
PORT = {port}
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path == "/":
            body = b"<html><body>upload</body></html>"
            self.send_response(200); self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
        elif self.path == "/api/config": self._json(200, {{}})
        elif self.path == "/api/images": self._json(200, [])
        elif self.path == "/uploads/smoke.png":
            # 上传后必须能按返回的 URL 真拿到图片
            import base64 as _b64
            raw = _b64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg=="
            )
            self.send_response(200); self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers(); self.wfile.write(raw)
        else: self._json(404, {{}})
    def do_POST(self):
        if self.path == "/api/images/upload":
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            if "application/json" in self.headers.get("Content-Type", ""):
                data = json.loads(body.decode("utf-8"))
                content = data.get("content") or data.get("data") or ""
                if content:
                    base64.b64decode(content)  # 真实接收文件字节
                    return self._json(201, {{"url": "/uploads/smoke.png"}})
            return self._json(400, {{"error": "缺少文件内容"}})
        self._json(404, {{}})
if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
'''


def test_smoke_accepts_real_upload_implementation(tmp_path):
    port = _free_port()
    root = tmp_path / "real-upload"
    _prepare(root, REAL_UPLOAD_APP, port)
    (root / "index.html").write_text(
        '<html><body><input type="file" id="f"><img id="preview" src="/uploads/smoke.png"><script>'
        'const fd=new FormData();fetch("/api/images/upload",{method:"POST",body:fd})'
        '</script></body></html>', encoding="utf-8")

    report = smoke_test(root, port, brief="用户可上传图像文件", require_upload=True)

    assert report["ok"] is True, report
    upload_check = next(c for c in report["checks"] if c["name"] == "真实文件上传")
    assert upload_check["ok"] is True
    assert report["upload_probe"]["mode"] == "base64-json"


def test_smoke_reports_actionable_error_for_fake_upload_response(tmp_path):
    """2xx 但不是上传响应时，必须报出具体问题和解决方案，而不是 GET  -> 0。"""
    port = _free_port()
    root = tmp_path / "wrong-response"
    wrong_app = GOOD_APP.replace(
        'if self.path == "/api/items":\n            # 必填校验生效时返回 400，冒烟应视为接口可达',
        'if self.path == "/api/items":\n            self._json(201, {{"batch": {{"name": "smoke.png", "imageCount": 0}}}}); return\n            # 必填校验生效时返回 400，冒烟应视为接口可达'
    )
    _prepare(root, wrong_app, port)
    (root / "index.html").write_text(
        '<html><body><input type="file" id="f"><img id="p"><script>'
        'const fd=new FormData();fetch("/api/items",{method:"POST",body:fd})'
        '</script></body></html>', encoding="utf-8")

    report = smoke_test(root, port, brief="用户可上传图像文件", require_upload=True)

    assert report["ok"] is False
    assert "上传" in report["error"]
    assert report.get("suggestion")
    assert "文件 URL" in report["error"] or "真实" in report["error"]


def test_wants_real_images_is_explicit_only():
    from p6.delivery_smoke import wants_real_images

    assert wants_real_images("宠物类别大全展示真实猫狗图片") is True
    assert wants_real_images("使用远程图片 URL 显示照片") is True
    assert wants_real_images("展示商品图片") is False
    assert wants_real_images("用户上传图片") is False


def test_frontend_real_image_gate_is_opt_in():
    from p6.delivery_builder import _validate_frontend

    html = ('<html><style></style><script>fetch("/api/items").catch(()=>{});'
            'const disabled=false;load();</script>'
            '<img src="https://example.com/cat.jpg" onerror="this.src=\'fallback\'">'
            '</html>')
    _validate_frontend(html, require_real_images=True)
    _validate_frontend('<html><style></style><script>fetch("/api/items").catch(()=>{});disabled;load();</script></html>')
    with pytest.raises(ValueError, match="onerror"):
        _validate_frontend(html.replace(' onerror="this.src=\'fallback\'"', ''),
                           require_real_images=True)


def test_real_image_smoke_checks_remote_url_without_affecting_normal_project(tmp_path, monkeypatch):
    import p6.delivery_smoke as smoke

    port = _free_port()
    root = tmp_path / "real-images"
    _prepare(root, GOOD_APP, port)
    (root / "index.html").write_text(
        '<html><body><img src="https://example.com/cat.jpg" '
        'onerror="this.src=\'fallback\'" alt="猫"></body></html>', encoding="utf-8")
    original = smoke._request

    def fake_request(url, method="GET", body=None, timeout=5.0):
        if url.startswith("https://example.com/"):
            return {"status": 200, "body": "", "content_type": "image/jpeg"}
        return original(url, method, body, timeout)

    monkeypatch.setattr(smoke, "_request", fake_request)
    report = smoke.smoke_test(root, port, brief="宠物类别大全展示真实猫狗图片",
                              require_real_images=True)
    assert report["ok"] is True, report
    by_name = {item["name"]: item for item in report["checks"]}
    assert by_name["远程图片回退"]["ok"] is True
    assert by_name["远程图片可达"]["ok"] is True
    assert report["remote_image_probe"]["content_type"] == "image/jpeg"

    normal = smoke.smoke_test(root, port, brief="普通记账系统")
    normal_names = {item["name"] for item in normal["checks"]}
    assert "远程图片可达" not in normal_names
    assert "远程图片回退" not in normal_names
