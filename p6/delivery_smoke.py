"""真实启动生成的交付物并打 API 的冒烟测试。

静态检查只能证明"代码长得像能跑"，本模块把它启动起来，实际请求接口，
断言没有 5xx、首页与 /api/config 可用，再关闭进程。报告写进 manifest，
让"放行靠证据"而不是靠字符串匹配。
"""
from __future__ import annotations

import base64
import json
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

HOST = "127.0.0.1"
RUNTIME_FILE = "runtime.json"
SMOKE_LOG = "smoke.log"

UPLOAD_HINTS = ("上传", "导入", "图片", "文件", "附件", "upload", "import",
                "image", "file", "attachment", "avatar", "photo", "缩略图")
REAL_IMAGE_HINTS = ("真实图片", "真实照片", "真实猫狗图片", "真实动物图片", "实拍图",
                    "远程图片", "网络图片", "在线图片", "图片url", "图片 url",
                    "https://", "http://", "照片")
IMAGE_URL_HOSTS = ("images.unsplash.com", "images.pexels.com", "upload.wikimedia.org",
                   "cdn.pixabay.com", "placehold.co")
# 1x1 透明 PNG，用于真实验证上传链路
TINY_PNG_BASE64 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAF"
    "AAH/q842iQAAAABJRU5ErkJggg=="
)


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _port_open(port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((HOST, port), timeout=timeout):
            return True
    except OSError:
        return False


def _method_paths(source: str, method: str) -> list[str]:
    """提取 do_GET / do_POST 方法体里出现的 /api 路径。"""
    marker = f"def do_{method}"
    start = source.find(marker)
    if start < 0:
        return []
    following = source.find("\n    def ", start + len(marker))
    segment = source[start : following if following > 0 else len(source)]
    paths: list[str] = []
    for path in re.findall(r"[\"'](/api/[^\"']+)[\"']", segment):
        path = path.split("?", 1)[0]
        if path not in paths:
            paths.append(path)
    return paths


def _request(url: str, method: str = "GET", body: Any = None,
             timeout: float = 5.0) -> dict[str, Any]:
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            return {"status": response.status, "body": raw[:2000],
                    "content_type": response.headers.get("Content-Type", "")}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        return {"status": exc.code, "body": raw[:2000],
                "content_type": exc.headers.get("Content-Type", "")}
    except Exception as exc:  # noqa: BLE001 - 冒烟需要把任何请求异常转成报告
        return {"status": 0, "body": "", "error": f"{type(exc).__name__}: {exc}"}


def needs_upload(brief: str, app_source: str, index_html: str) -> bool:
    """根据需求文本/产物判断该项目是否要求真实文件上传。"""
    # 需求文本最权威：有 brief 时只看 brief，避免产物里的通用词误触发。
    corpus = (brief or f"{app_source}\n{index_html}").lower()
    upload_verbs = ("上传", "导入", "upload", "import", "选择文件", "选择图片")
    upload_nouns = ("图片", "图像", "文件", "附件", "image", "file", "photo", "头像", "缩略图")
    has_verb = any(word in corpus for word in upload_verbs)
    has_noun = any(word in corpus for word in upload_nouns)
    return has_verb and has_noun


def wants_real_images(brief: str) -> bool:
    """仅当需求明确要求真实/远程图片时启用远程图片模式。"""
    corpus = (brief or "").lower()
    return any(hint in corpus for hint in REAL_IMAGE_HINTS)


def _remote_image_candidates(*sources: str) -> list[str]:
    urls: list[str] = []
    for source in sources:
        urls.extend(re.findall(r"https?://[^\s\"'<>)]+", source or ""))
    seen: set[str] = set()
    candidates: list[str] = []
    for url in urls:
        clean = url.replace("&amp;", "&").rstrip(".,;")
        if clean in seen:
            continue
        seen.add(clean)
        lowered = clean.lower()
        if "www.w3.org" in lowered:
            continue
        looks_like_image = bool(re.search(r"\.(png|jpe?g|gif|webp|svg)(\?|$)", lowered)) \
            or any(host in lowered for host in IMAGE_URL_HOSTS)
        if looks_like_image:
            candidates.append(clean)
    return candidates


def _upload_paths(post_paths: list[str]) -> list[str]:
    """上传接口优先：upload/import 最前，batch/category 这类资源接口最后。"""
    def score(path: str) -> int:
        lowered = path.lower()
        if "upload" in lowered or "import" in lowered:
            return 0
        if any(word in lowered for word in ("image", "file", "photo", "avatar", "图片", "附件")):
            return 1
        if "batch" in lowered or "category" in lowered:
            return 3
        return 2
    return sorted(post_paths, key=score)


def _looks_like_upload_response(payload: str) -> bool:
    """2xx 且响应必须给出文件地址/文件对象，排除“创建批次”之类误命中。"""
    if _extract_upload_url(payload):
        return True
    lowered = payload.lower()
    return any(word in lowered for word in (
        '"image"', '"file"', '"filename"', '"thumbnail"',
        '"url"', '"path"', '"images"', "图片", "文件",
    ))


def _probe_upload(base: str, post_paths: list[str]) -> dict[str, Any]:
    """真实上传一张 PNG，验证接口接收二进制内容而非仅文件名。"""
    png = base64.b64decode(TINY_PNG_BASE64)
    attempts: list[dict[str, Any]] = []
    for path in _upload_paths(post_paths)[:6]:
        boundary = "----p6smoke"
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="smoke.png"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode() + png + f"\r\n--{boundary}--\r\n".encode()
        req = urllib.request.Request(
            base + path, data=body, method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as response:
                payload = response.read().decode("utf-8", "replace")
                attempts.append({"path": path, "mode": "multipart",
                                 "status": response.status, "body": payload[:300]})
                if 200 <= response.status < 300 and _looks_like_upload_response(payload):
                    return {"ok": True, "path": path, "mode": "multipart",
                            "attempts": attempts, "response": payload[:500],
                            "verify": _verify_uploaded_image(base, payload)}
        except urllib.error.HTTPError as exc:
            attempts.append({"path": path, "mode": "multipart",
                             "status": exc.code,
                             "body": exc.read().decode("utf-8", "replace")[:200]})
        except Exception as exc:  # noqa: BLE001
            attempts.append({"path": path, "mode": "multipart", "status": 0,
                             "error": str(exc)[:200]})

        # 部分实现用 base64 JSON 接收文件
        json_body = json.dumps({
            "filename": "smoke.png",
            "name": "smoke.png",
            "content": TINY_PNG_BASE64,
            "data": TINY_PNG_BASE64,
            "content_base64": TINY_PNG_BASE64,
            "content_type": "image/png",
        }).encode("utf-8")
        req = urllib.request.Request(
            base + path, data=json_body, method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as response:
                payload = response.read().decode("utf-8", "replace")
                attempts.append({"path": path, "mode": "base64-json",
                                 "status": response.status, "body": payload[:300]})
                if 200 <= response.status < 300 and _looks_like_upload_response(payload):
                    return {"ok": True, "path": path, "mode": "base64-json",
                            "attempts": attempts, "response": payload[:500],
                            "verify": _verify_uploaded_image(base, payload)}
        except urllib.error.HTTPError as exc:
            attempts.append({"path": path, "mode": "base64-json",
                             "status": exc.code,
                             "body": exc.read().decode("utf-8", "replace")[:200]})
        except Exception as exc:  # noqa: BLE001
            attempts.append({"path": path, "mode": "base64-json", "status": 0,
                             "error": str(exc)[:200]})
    return {"ok": False, "attempts": attempts,
            "error": "所有候选接口均未接受真实文件内容"}


def _extract_upload_url(response_text: str) -> str:
    """从上传响应中提取可能的文件 URL/路径。"""
    try:
        payload = json.loads(response_text)
    except ValueError:
        match = re.search(r"[\"'](?:url|path|href|src)[\"']\s*:\s*[\"']([^\"']+)[\"']",
                          response_text, re.I)
        return match.group(1) if match else ""
    found: list[str] = []

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 3 or len(found) >= 5:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                if str(key).lower() in ("url", "path", "href", "src", "thumbnail", "file_url") \
                        and isinstance(value, str) and value:
                    found.append(value)
                walk(value, depth + 1)
        elif isinstance(node, list):
            for item in node[:5]:
                walk(item, depth + 1)

    walk(payload)
    return next((item for item in found if item.startswith("/") or "://" in item), "")


def _verify_uploaded_image(base: str, response_text: str) -> dict[str, Any]:
    """上传成功后，真正 GET 文件地址，确认是图片且可访问。"""
    url = _extract_upload_url(response_text)
    if not url:
        return {"ok": False, "error": "上传响应中没有可访问的文件 URL/路径", "url": ""}
    target = url if "://" in url else base + ("" if url.startswith("/") else "/") + url
    response = _request(target, "GET", timeout=8)
    content_type = response.get("content_type", "").lower()
    ok = response["status"] == 200 and content_type.startswith("image/")
    return {
        "ok": ok,
        "url": url,
        "status": response["status"],
        "content_type": response.get("content_type", ""),
        "error": "" if ok else f"文件不可访问或不是图片：HTTP {response['status']} {content_type}",
    }


def _suggest_fix(checks: list[dict[str, Any]], report: dict[str, Any]) -> str:
    """把失败项翻译成可执行的中文建议，避免只报一个状态码。"""
    failed = [item["name"] for item in checks if not item["ok"]]
    suggestions: list[str] = []
    if "首页" in failed:
        suggestions.append("检查 app.py 是否在 127.0.0.1 启动、GET / 是否返回 HTML")
    if "配置接口" in failed:
        suggestions.append("补齐 GET /api/config，返回 JSON 配置对象")
    if any(name.startswith("接口探测") for name in failed):
        suggestions.append("修复报错的 /api 接口，确保无 5xx；4xx 参数校验属正常")
    if "上传控件" in failed:
        suggestions.append("前端改用 <input type=\"file\"> + FormData/base64 上传，不要用文本框填文件名")
    if "真实文件上传" in failed:
        suggestions.append("后端实现真实 multipart 或 base64 文件接收，把文件字节保存到 uploads/")
    if "上传文件可访问" in failed:
        suggestions.append("上传成功后返回可访问的文件 URL/路径，并提供 GET 接口返回 image/* 内容")
    if "前端显示图片" in failed:
        suggestions.append("前端列表用 <img src=\"后端返回的URL\"> 显示真实缩略图")
    if "远程图片回退" in failed:
        suggestions.append("远程图片必须带 onerror 回退到内联 SVG，且至少配置一个 https 图片 URL")
    if "远程图片可达" in failed:
        suggestions.append("检查远程图片 URL 是否返回 200 与 image/*；必要时换用固定白名单图片地址")
    if not suggestions:
        suggestions.append("根据 smoke.json 的 checks 逐项修复后重新生成交付物")
    return "；".join(suggestions)


def _check(name: str, method: str, path: str, response: dict[str, Any],
           ok: bool) -> dict[str, Any]:
    return {
        "name": name,
        "method": method,
        "path": path,
        "status": response.get("status", 0),
        "ok": ok,
        "content_type": response.get("content_type", ""),
        "body_excerpt": response.get("body", "")[:200],
        "error": response.get("error", ""),
    }


def smoke_test(root: Path, port: int, *, timeout_s: float = 20.0,
               probe_limit: int = 12, brief: str = "",
               require_upload: bool | None = None,
               require_real_images: bool | None = None) -> dict[str, Any]:
    """启动 root/app.py，真实请求接口并返回结构化报告。"""
    checks: list[dict[str, Any]] = []
    runtime_path = root / RUNTIME_FILE
    if runtime_path.is_file():
        try:
            runtime_path.unlink()
        except OSError:
            pass

    log_path = root / SMOKE_LOG
    log_file = open(log_path, "w", encoding="utf-8")
    try:
        process = subprocess.Popen(
            [sys.executable, "app.py", "--port", str(port)],
            cwd=str(root), stdout=log_file, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
    finally:
        log_file.close()

    actual_port: int | None = None
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        # 生成器注入的兼容层会写 runtime.json 报告实际端口（可能被顺延）；
        # 没有该文件时（如手写/旧版 app.py）直接用指定端口探测。
        candidate = _read_json(runtime_path).get("port")
        if not isinstance(candidate, int):
            candidate = port
        if _port_open(candidate):
            actual_port = candidate
            break
        if process.poll() is not None:
            break
        time.sleep(0.2)

    if actual_port is None:
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-600:] \
            if log_path.is_file() else ""
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        return {"ok": False, "stage": "startup", "checks": checks,
                "error": "生成的服务未能启动", "log": tail}

    base = f"http://{HOST}:{actual_port}"
    report: dict[str, Any] = {"ok": True, "stage": "api", "checks": checks,
                              "port": actual_port, "url": base + "/"}

    home = _request(base + "/")
    home_ok = home["status"] == 200 and "<html" in home.get("body", "").lower()
    checks.append(_check("首页", "GET", "/", home, home_ok))

    config = _request(base + "/api/config")
    config_ok = config["status"] == 200
    if config_ok:
        try:
            json.loads(config.get("body", ""))
        except ValueError:
            config_ok = False
    checks.append(_check("配置接口", "GET", "/api/config", config, config_ok))

    app_source = ""
    app_path = root / "app.py"
    if app_path.is_file():
        app_source = app_path.read_text(encoding="utf-8")
    get_paths = _method_paths(app_source, "GET")
    post_paths = _method_paths(app_source, "POST")
    api_bodies: list[str] = []
    probed = 0
    seen: set[tuple[str, str]] = set()
    for path, method in [(p, "GET") for p in get_paths] + [(p, "POST") for p in post_paths]:
        if probed >= probe_limit:
            break
        if path == "/api/config" or (path, method) in seen:
            continue
        seen.add((path, method))
        probed += 1
        response = _request(base + path, method, {} if method == "POST" else None)
        api_bodies.append(str(response.get("body", "")))
        # 4xx 表示参数校验生效；5xx 才是真失败。
        reachable = 200 <= response["status"] < 500
        checks.append(_check(f"接口探测-{probed}", method, path, response, reachable))

    index_html = (root / "index.html").read_text(encoding="utf-8") \
        if (root / "index.html").is_file() else ""
    if require_real_images is None:
        require_real_images = wants_real_images(brief) if brief else False
    if require_real_images:
        candidates = _remote_image_candidates(index_html, *api_bodies)
        has_fallback = "onerror" in index_html.lower()
        checks.append(_check("远程图片回退", "STATIC", "index.html",
                             {"status": 200 if has_fallback else 0},
                             bool(candidates) and has_fallback))
        if candidates:
            probe = _request(candidates[0], timeout=8)
            reachable = probe["status"] == 200 and \
                str(probe.get("content_type", "")).lower().startswith("image/")
            checks.append(_check("远程图片可达", "GET", candidates[0], probe, reachable))
            report["remote_image_probe"] = {
                "url": candidates[0], "status": probe["status"],
                "content_type": probe.get("content_type", ""), "ok": reachable,
            }
        else:
            checks.append(_check("远程图片可达", "STATIC", "index.html",
                                 {"status": 0}, False))
            report["remote_image_probe"] = {
                "ok": False, "error": "页面中没有远程图片 URL",
            }
    if require_upload is None:
        # 只有需求文本明确提到上传才检查；无 brief 时不猜，避免误伤旧产物。
        require_upload = needs_upload(brief, "", "") if brief else False
    if require_upload:
        has_file_input = bool(re.search(r"<input[^>]+type=[\"']file[\"']", index_html, re.I))
        has_formdata = "FormData" in index_html or "base64" in index_html.lower()
        checks.append(_check("上传控件", "STATIC", "index.html",
                             {"status": 200 if has_file_input else 0},
                             has_file_input and has_formdata))
        if has_file_input and has_formdata:
            upload = _probe_upload(base, post_paths)
            checks.append(_check("真实文件上传", "POST", upload.get("path", "(none)"),
                                 {"status": 200 if upload.get("ok") else 0,
                                  "body": upload.get("error", "")},
                                 bool(upload.get("ok"))))
            verify = upload.get("verify") or {
                "ok": False, "error": "上传未成功，无法验证文件可访问"}
            checks.append(_check("上传文件可访问", "GET", verify.get("url", "(none)"),
                                 {"status": verify.get("status", 0),
                                  "content_type": verify.get("content_type", ""),
                                  "error": verify.get("error", "")},
                                 bool(verify.get("ok"))))
            has_img_tag = bool(re.search(r"<img\b", index_html, re.I))
            checks.append(_check("前端显示图片", "STATIC", "index.html",
                                 {"status": 200 if has_img_tag else 0},
                                 has_img_tag))
            report["upload_probe"] = upload
        else:
            report["upload_probe"] = {
                "ok": False,
                "error": "需求要求上传但前端缺少文件选择或真实上传代码",
            }

    report["ok"] = all(item["ok"] for item in checks)
    if not report["ok"]:
        details = []
        for item in checks:
            if item["ok"]:
                continue
            reason = item.get("error") or item.get("body_excerpt") or f"HTTP {item['status']}"
            details.append(f"{item['name']}（{item['method']} {item['path']}）失败：{reason}")
        report["error"] = "；".join(details)
        probe = report.get("upload_probe") or {}
        if probe.get("error"):
            report["error"] += "；上传诊断：" + str(probe["error"])
        if probe.get("verify", {}).get("error"):
            report["error"] += "；文件验证：" + probe["verify"]["error"]
        report["suggestion"] = _suggest_fix(checks, report)

    # 关闭进程，避免占用端口或留下孤儿进程。
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    try:
        runtime_path.unlink()
    except OSError:
        pass
    tail = log_path.read_text(encoding="utf-8", errors="replace")[-600:] \
        if log_path.is_file() else ""
    if tail.strip():
        report["log"] = tail
    return report
