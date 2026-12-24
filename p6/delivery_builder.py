"""Build a runnable frontend + backend deliverable from a completed trial.

The builder asks the configured model for the Python backend and the matching
static frontend in separate calls, then writes them into
artifacts/deliverables/<trial_id>/. Generated apps use only the Python standard
library and in-memory state.
"""
from __future__ import annotations

import ast
import base64
import html
import json
import mimetypes
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from orchestrator.sandbox.ai_client import AIClient
from orchestrator.sandbox.exceptions import SandboxOutputFormatError

from .delivery_smoke import needs_upload, smoke_test, wants_real_images
from .workflow_trials import is_dev_fallback_error as is_model_unavailable_error

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DELIVERABLES_ROOT = PROJECT_ROOT / "artifacts" / "deliverables"
PORT_START = 3100

CORS_BLOCK = '''# --- P6 兼容层：允许以 file:// 直接打开前端时跨域访问本服务 ---
def _p6_enable_cors():
    import http.server as _p6_http

    handler_cls = None
    for _p6_value in list(globals().values()):
        if (isinstance(_p6_value, type)
                and issubclass(_p6_value, _p6_http.BaseHTTPRequestHandler)
                and _p6_value is not _p6_http.BaseHTTPRequestHandler):
            handler_cls = _p6_value
            break
    if handler_cls is None or getattr(handler_cls, "_p6_cors_ready", False):
        return

    def _p6_do_options(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    _p6_original_send_header = handler_cls.send_header

    def _p6_send_header(self, keyword, value):
        if str(keyword).lower() == "content-type":
            _p6_original_send_header(self, "Access-Control-Allow-Origin", "*")
        _p6_original_send_header(self, keyword, value)

    handler_cls.do_OPTIONS = _p6_do_options
    handler_cls.send_header = _p6_send_header
    handler_cls._p6_cors_ready = True


_p6_enable_cors()
'''

AUTO_PORT_BLOCK = '''# --- P6 兼容层：端口被占用时自动顺延，并记录实际监听地址 ---
def _p6_enable_auto_port():
    import json as _p6_json
    import os as _p6_os
    import socket as _p6_socket

    _p6_base = globals().get("ThreadingHTTPServer")
    if _p6_base is None or getattr(_p6_base, "_p6_auto_port_v2", False):
        return

    def _p6_port_busy(host, port):
        probe = "127.0.0.1" if host in ("", "0.0.0.0", "::") else host
        try:
            with _p6_socket.create_connection((probe, port), timeout=0.3):
                return True
        except OSError:
            return False

    class _p6AutoPortServer(_p6_base):
        _p6_auto_port_v2 = True

        def __init__(self, server_address, handler_cls, bind_and_activate=True):
            host = server_address[0]
            port = server_address[1]
            last_error = None
            for _ in range(50):
                if _p6_port_busy(host, port):
                    port += 1
                    continue
                try:
                    super().__init__((host, port), handler_cls, bind_and_activate)
                    break
                except OSError as error:
                    last_error = error
                    try:
                        self.socket.close()
                    except OSError:
                        pass
                    port += 1
            else:
                raise last_error
            actual = self.server_address[1]
            try:
                runtime_path = _p6_os.path.join(
                    _p6_os.path.dirname(_p6_os.path.abspath(__file__)), "runtime.json")
                with open(runtime_path, "w", encoding="utf-8") as runtime_file:
                    _p6_json.dump({"pid": _p6_os.getpid(), "port": actual,
                                   "url": f"http://{host}:{actual}/"},
                                  runtime_file, ensure_ascii=False)
            except OSError:
                pass

        def serve_forever(self, poll_interval=0.5):
            print(f"P6 实际监听地址: http://{self.server_address[0]}:{self.server_address[1]}/", flush=True)
            super().serve_forever(poll_interval)

    globals()["ThreadingHTTPServer"] = _p6AutoPortServer


_p6_enable_auto_port()
'''

FILE_FALLBACK_TEMPLATE = """<script>
/* P6 兼容层：直接双击打开本文件时，自动把接口请求转发到本地后端 */
(function () {
  var BASE = 'http://127.0.0.1:{port}';
  var HINT = '无法连接后端（' + BASE + '）。请在该目录执行 python app.py --port {port}，再访问 ' + BASE;
  function p6Banner(message) {
    var box = document.getElementById('p6-request-banner');
    if (!box) {
      box = document.createElement('div');
      box.id = 'p6-request-banner';
      box.setAttribute('role', 'alert');
      box.style.cssText = 'position:fixed;top:0;left:0;right:0;z-index:99999;padding:10px 16px;' +
        'background:#b91c1c;color:#fff;font:14px/1.5 sans-serif;text-align:center;';
      document.body.appendChild(box);
    }
    box.textContent = message;
    box.style.display = 'block';
    clearTimeout(box._p6Timer);
    box._p6Timer = setTimeout(function () { box.style.display = 'none'; }, 5000);
  }
  window.p6Banner = p6Banner;
  var original = window.fetch;
  window.fetch = function (input, init) {
    var url = typeof input === 'string' ? input : (input && input.url) || '';
    if (location.protocol === 'file:' && url.charAt(0) === '/') {
      url = BASE + url;
    }
    return original.call(window, url, init).catch(function (error) {
      var message = (error && error.message) || '';
      if (message.indexOf('Could not connect') >= 0 || message.indexOf('Failed to fetch') >= 0) {
        p6Banner(HINT);
        throw new Error(HINT);
      }
      p6Banner('请求失败：' + message);
      throw error;
    });
  };
})();
</script>
"""

BACKEND_SYSTEM = """你是开发 Agent，只生成 Python 后端源码。
只输出一个 JSON 对象：{"app_py": "<完整 Python 源码>"}，不要输出解释文字或代码围栏。
规则：
- 只用 Python 标准库；单文件；使用 ThreadingHTTPServer 和 BaseHTTPRequestHandler。
- argparse 提供 --port，默认 3100；HOST 默认 127.0.0.1；定义 if __name__ == "__main__":。
- GET / 读取同目录 index.html 并返回 text/html；不要把 HTML 嵌进 app.py。
- 必须实现 GET /api/config，以及覆盖需求验收条件的增删改查/检索接口。
- 状态保存在内存中，用 threading.RLock 保护；返回 JSON，正确处理 400/404。
- 任何改变状态的操作（认领/审核/归还等）必须校验当前状态与必填字段，失败返回明确中文错误；成功返回的 JSON 必须包含变更后的完整对象（含新状态），便于前端即时刷新。
- 若需求涉及上传/导入/图片/文件/附件：必须实现真实文件上传接口，用 multipart/form-data 或 base64 JSON 接收文件二进制内容，保存到同目录 uploads/ 下并返回可访问的 URL/路径；元数据（文件名、大小、类型）可存内存，但文件字节必须落盘，不能只接收文件名字符串。必须提供下载/查看已上传文件的 GET 接口，返回正确 Content-Type。禁止用假文件名冒充上传。
- 代码控制在 450 行以内（若需实现文件上传解析可适当放宽），接口路径必须明确、稳定，供前端逐一对接。"""

FRONTEND_SYSTEM = """你是开发 Agent，只生成静态前端页面。
只输出一个 JSON 对象：{"index_html": "<完整 HTML 源码>"}，不要输出解释文字或代码围栏。
规则：
- 输出完整 HTML 文档，CSS 与 JS 全部内联；中文界面；不要使用 CDN 或第三方库。
- 必须通过 fetch() 调后端源码中实现的每个 /api 接口，不得用假数据冒充后端。
- 提供真实可操作的表单、列表、筛选、状态反馈、空状态和错误提示；界面美观。
- 所有提交类按钮（发布/认领/审核/删除等）必须：校验必填字段并在页面显示中文原因；请求期间禁用按钮并显示"处理中"；成功后显示中文成功提示并立即重新拉取列表刷新；失败时显示后端返回的中文错误且不关闭表单。
- 认领/审核等状态变更入口必须在列表项上清晰可见（如带明确文字的按钮），点击后展开或显示必填字段表单，不要让用户在没有提示的情况下无法提交。
- 若需求涉及上传/导入/图片/文件/附件：必须提供 <input type="file"> 选择本地文件，用 FormData 或读取文件为 base64 后 fetch 上传真实文件内容；列表必须用 <img src="后端返回的URL"> 显示真实缩略图（或链接到后端文件接口）。禁止用 textarea/输入框填文件名来冒充上传。上传前校验文件大小与类型并在页面显示中文错误；上传中禁用按钮；成功后刷新列表显示新文件。
- 代码控制在 500 行以内，确保可直接打开并由 app.py 在 127.0.0.1:3100 提供。
- 视觉风格采用「绿白」现代风：主色青绿 #2FA36B、深绿 #173B2C、浅绿背景 #F6FBF8、卡片白底 #FFFFFF、浅色描边 #D5EBDE；圆角 12–18px、柔和阴影、按钮与标签用主色点缀。禁止使用黄色/橙色作为主色调。
- 页面必须是「双层界面」结构：第一层是入口页（landing），包含品牌标识、大标题 Hero、功能入口卡片、数据统计；第二层是应用内页，点击入口卡片或「进入应用」按钮切换到内页。内页用左侧深色侧边栏导航 + 顶栏搜索 + 卡片网格内容区；内页提供「返回入口页」入口。两层都在同一个 HTML 里用 JS 切换显示，不要做成两个文件。
- 界面要精致：卡片 hover 微交互、清晰的空状态、加载与成功/失败中文提示、标签与图标点缀；配色与布局保持整套统一。
- 必须加入卡通/插画元素让页面生动（禁止只用纯文字色块）：用内联 SVG 手绘可爱的卡通吉祥物或主题插画（例如：抱着书本微笑的拟人笔记本、堆叠的书本、举着灯泡的小人、笑脸便签），放在入口页 Hero 区、空状态和侧边栏；SVG 用绿白配色、圆润线条、简单几何形状（圆/椭圆/路径）绘制，不要引用外部图片。同时在标题、按钮、标签、功能卡片里自然使用 emoji（如 📚✨⭐💬🔍✍️）增加亲和力。入口页 Hero 区要有一幅较明显的卡通插画作为视觉焦点，不要只有文字和纯色块。
- 视觉层次要丰富：使用渐变背景（浅绿到白）、装饰性圆形/气泡背景、卡片悬浮阴影与圆角、图标徽章；但保持绿白主色调统一，不要花哨刺眼。"""

REMOTE_IMAGE_SYSTEM = """- 仅当需求明确要求真实图片/真实照片时生效：允许在 <img src> 中使用固定的 https:// 图片 URL，但不得引入外部 CSS/JS/字体或 CDN。
- 每张远程图片必须写 onerror 回退到内联 SVG 卡通占位图，并为 <img> 提供中文 alt；远程图片必须与分类/条目一一对应，不得使用随机图片。
- 图片 URL 固定写在前端代码中，不要在运行时向用户索取任意 URL；不要在后端抓取外部网页，避免 SSRF。"""

LOCAL_APP_TEMPLATE = '''import argparse
import base64
import json
import mimetypes
import re
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PROJECT = __PROJECT__
ITEMS = __ITEMS__
UPLOAD_REQUIRED = __UPLOAD__
UPLOAD_DIR = BASE_DIR / "uploads"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _bytes(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _raw(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return b""
        return self.rfile.read(length) if length else b""

    def _save_upload(self, raw):
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" in content_type:
            match = re.search(r"boundary=([^;]+)", content_type)
            if not match:
                return None
            boundary = match.group(1).strip().strip('"')
            for part in raw.split(("--" + boundary).encode()):
                if b"filename=" not in part:
                    continue
                head, _, body = part.partition(b"\\r\\n\\r\\n")
                data = body.rsplit(b"\\r\\n", 1)[0]
                filename = re.search(br'filename="([^"]+)"', head)
                original = filename.group(1).decode("utf-8", "replace") if filename else "upload.png"
                suffix = Path(original).suffix or ".png"
                saved = uuid.uuid4().hex + suffix
                UPLOAD_DIR.mkdir(exist_ok=True)
                (UPLOAD_DIR / saved).write_bytes(data)
                return {"ok": True, "url": "/uploads/" + saved,
                        "file": {"name": original, "saved": saved, "size": len(data)}}
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            return None
        content = payload.get("content") or payload.get("data") or ""
        if not content:
            return None
        data = base64.b64decode(content.split(",", 1)[-1])
        original = str(payload.get("filename") or "upload.png")
        suffix = Path(original).suffix or ".png"
        saved = uuid.uuid4().hex + suffix
        UPLOAD_DIR.mkdir(exist_ok=True)
        (UPLOAD_DIR / saved).write_bytes(data)
        return {"ok": True, "url": "/uploads/" + saved,
                "file": {"name": original, "saved": saved, "size": len(data)}}

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self._bytes(200, (BASE_DIR / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/config":
            self._json(200, {"ok": True, "appName": PROJECT, "mode": "local-fallback",
                             "itemCount": len(ITEMS), "uploadRequired": UPLOAD_REQUIRED})
        elif path == "/api/items":
            self._json(200, ITEMS)
        elif path == "/api/requirements":
            self._json(200, ITEMS)
        elif path == "/api/uploads":
            files = []
            if UPLOAD_DIR.is_dir():
                files = [{"name": item.name, "url": "/uploads/" + item.name}
                         for item in sorted(UPLOAD_DIR.iterdir()) if item.is_file()]
            self._json(200, files)
        elif path.startswith("/uploads/"):
            name = path.rsplit("/", 1)[-1]
            candidate = (UPLOAD_DIR / name).resolve()
            if candidate.parent != UPLOAD_DIR.resolve() or not candidate.is_file():
                self._json(404, {"ok": False, "error": "文件不存在"})
                return
            content_type = mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
            self._bytes(200, candidate.read_bytes(), content_type)
        else:
            self._json(404, {"ok": False, "error": "接口不存在"})

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        raw = self._raw()
        if path == "/api/items":
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                self._json(400, {"ok": False, "error": "请求体必须是 JSON"})
                return
            title = str(payload.get("title") or "").strip()
            if not title:
                self._json(400, {"ok": False, "error": "标题必填"})
                return
            item = {"id": "ITEM-" + uuid.uuid4().hex[:8], "title": title,
                    "acceptance": str(payload.get("acceptance") or "")}
            ITEMS.append(item)
            self._json(201, {"ok": True, "item": item})
        elif path == "/api/upload":
            saved = self._save_upload(raw)
            if saved:
                self._json(200, saved)
            else:
                self._json(400, {"ok": False, "error": "未收到有效文件"})
        else:
            self._json(404, {"ok": False, "error": "接口不存在"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=__PORT__)
    args = parser.parse_args()
    (BASE_DIR / "runtime.json").write_text(
        json.dumps({"port": args.port, "url": "http://" + HOST + ":" + str(args.port) + "/"},
                   ensure_ascii=False), encoding="utf-8")
    ThreadingHTTPServer((HOST, args.port), Handler).serve_forever()
'''

LOCAL_INDEX_TEMPLATE = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__PROJECT__</title>
<style>
:root{--main:__MAIN__;--dark:__DARK__;--bg:__BG__;--line:__LINE__;--muted:__MUTED__}
*{box-sizing:border-box}body{margin:0;font-family:"PingFang SC","Microsoft YaHei",system-ui,sans-serif;background:var(--bg);color:var(--dark)}
header{padding:28px 20px 18px;background:linear-gradient(180deg,var(--bg),#fff);border-bottom:1px solid var(--line)}
.hero{max-width:980px;margin:auto;display:flex;gap:18px;align-items:center}.logo{width:60px;height:60px;border-radius:20px;background:linear-gradient(135deg,var(--main),var(--line));display:grid;place-items:center;font-size:30px}
h1{margin:0;font-size:25px}h1 span{color:var(--main)}p{margin:8px 0;color:var(--muted);line-height:1.7}
main{max-width:980px;margin:22px auto;padding:0 20px 50px}.panel{background:#fff;border:1.5px solid var(--line);border-radius:18px;padding:18px;box-shadow:0 10px 26px #173b5c0d;margin-bottom:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:16px}.card{background:#fff;border:1.5px solid var(--line);border-radius:16px;overflow:hidden}.card img{width:100%;height:150px;object-fit:cover;display:block;background:var(--bg)}
.card-body{padding:12px}.card h3{margin:0 0 6px;font-size:16px}.card small{color:var(--muted)}.tag{display:inline-block;padding:2px 9px;border-radius:999px;background:var(--bg);color:var(--main);font-size:11px;font-weight:800;margin-bottom:6px}
button{border:1.5px solid var(--line);background:#fff;color:var(--dark);border-radius:12px;padding:9px 14px;font-weight:700;cursor:pointer}button.on{background:var(--main);color:#fff}button:disabled{opacity:.6;cursor:not-allowed}
input{border:1.5px solid var(--line);border-radius:12px;padding:9px 12px;width:100%;max-width:320px}.note{font-size:12px;color:var(--muted);margin-top:12px}.empty{text-align:center;padding:30px;color:var(--muted)}
</style>
</head>
<body>
<section id="landing" style="display:__LANDING_DISPLAY__">
<header><div class="hero"><div class="logo">__HERO_EMOJI__</div><div><h1>__PROJECT__</h1><p>欢迎来到 __PROJECT__，点击进入应用查看真实接口数据。</p></div></div></header>
<div style="max-width:980px;margin:26px auto;padding:0 20px"><button id="enterApp" class="on">进入应用 →</button></div>
</section>
<main id="app" style="display:__APP_DISPLAY__">
__APP_BACK__
<section class="panel">
  <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
    <input id="title" placeholder="输入标题后新增"><button id="add">新增条目</button>
    __UPLOAD_HTML__
    <button id="loading" disabled>加载中…</button>
  </div>
  <div class="note">生成模式：本地规则补跑（模型网关不可用时自动启用）。</div>
</section>
<section class="grid" id="grid"><img src="__IMAGE_URL__" onerror="fallback(this)" alt="__PROJECT__ 图片" style="display:none"><div class="empty">加载中…</div></section>
</main>
<script>
const ITEMS=__ITEMS_JSON__;
const UPLOAD=__UPLOAD__;
function fallback(img){img.onerror=null;img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="400" height="260"><rect width="400" height="260" fill="#E8F4FF"/><text x="200" y="145" text-anchor="middle" font-size="64">✨</text></svg>');}
async function load(){
  const btn=document.getElementById('loading');btn.disabled=false;btn.textContent='加载中…';
  try{
    const [cfg,items]=await Promise.all([fetch('/api/config').then(r=>r.json()),fetch('/api/items').then(r=>r.json())]);
    render(items);btn.textContent='已加载 '+cfg.itemCount+' 条';
  }catch(e){btn.textContent='加载失败：'+e.message;}
}
function render(items){
  const grid=document.getElementById('grid');
  grid.innerHTML=items.length?items.map((x,i)=>'<article class="card"><span class="tag">条目 '+(i+1)+'</span><img src="__IMAGE_URL__" onerror="fallback(this)" alt="'+String(x.title||'').replace(/"/g,'&quot;')+'"><div class="card-body"><h3>'+String(x.title||'')+'</h3><small>'+String(x.acceptance||'')+'</small></div></article>').join(''):'<div class="panel empty">✨ 暂无条目</div>';
}
document.getElementById('add').onclick=async()=>{
  const btn=document.getElementById('add');btn.disabled=true;
  try{
    const title=document.getElementById('title').value.trim();if(!title)throw Error('标题必填');
    const res=await fetch('/api/items',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({title:title})});
    const data=await res.json();if(!res.ok)throw Error(data.error||'新增失败');
    document.getElementById('title').value='';await load();
  }catch(e){alert('新增失败：'+e.message);}finally{btn.disabled=false;}
};
__UPLOAD_JS__
__VIEW_JS__
load();
</script>
</body>
</html>
'''


LOCAL_REAL_IMAGE_URL = "https://images.unsplash.com/photo-1514888286974-6c03e2ca1dba?w=400&q=75"
LOCAL_SVG_IMAGE = ("data:image/svg+xml;base64," + base64.b64encode(
    '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="260">'
    '<rect width="400" height="260" fill="#E8F4FF"/>'
    '<text x="200" y="145" text-anchor="middle" font-size="64">✨</text></svg>'
    .encode("utf-8")).decode("ascii"))

LOCAL_THEMES = {
    "blue": {"main": "#2F86D6", "dark": "#173B5C", "bg": "#F2F9FF", "line": "#CFE6F7", "muted": "#6B87A6", "emoji": "✨"},
    "pink": {"main": "#D81B60", "dark": "#6B1F45", "bg": "#FFF0F6", "line": "#F8BBD0", "muted": "#9C5A78", "emoji": "🌸"},
    "green": {"main": "#2FA36B", "dark": "#173B2C", "bg": "#F6FBF8", "line": "#D5EBDE", "muted": "#6B8A7A", "emoji": "🌿"},
    "purple": {"main": "#7B1FA2", "dark": "#3E2450", "bg": "#F8F1FF", "line": "#E1CCF2", "muted": "#806A96", "emoji": "💜"},
    "orange": {"main": "#E66A1F", "dark": "#5A3318", "bg": "#FFF8F0", "line": "#F7D9B8", "muted": "#98745A", "emoji": "🍊"},
}


def _theme_from_feedback(feedback: str) -> dict[str, str]:
    text = (feedback or "").lower()
    if any(word in text for word in ("粉色", "粉红", "pink", "少女")):
        return LOCAL_THEMES["pink"]
    if any(word in text for word in ("绿色", "青绿", "green")):
        return LOCAL_THEMES["green"]
    if any(word in text for word in ("紫色", "purple")):
        return LOCAL_THEMES["purple"]
    if any(word in text for word in ("橙色", "黄色", "orange", "暖色")):
        return LOCAL_THEMES["orange"]
    if any(word in text for word in ("蓝色", "浅蓝", "blue")):
        return LOCAL_THEMES["blue"]
    return LOCAL_THEMES["blue"]


def _two_views_from_feedback(feedback: str) -> bool:
    text = (feedback or "").lower()
    return any(word in text for word in ("两个界面", "双界面", "界面跳转", "页面跳转", "入口页", "跳转到", "landing"))


def _brief_project(brief: str) -> str:
    for line in (brief or "").splitlines():
        if line.startswith("项目名称："):
            return line.split("：", 1)[1].strip() or "生成的应用"
    return "生成的应用"


def _brief_items(brief: str, project: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for line in (brief or "").splitlines():
        matched = re.match(r"(REQ-\d+)\s+(.+?)\s*\|\s*验收：(.*)", line)
        if matched:
            items.append({"id": matched.group(1), "title": matched.group(2).strip(),
                          "acceptance": matched.group(3).strip()[:180]})
    if not items:
        items.append({"id": "ITEM-001", "title": project,
                      "acceptance": (brief or "可运行的最小原型").strip()[:180]})
    return items[:12]


def _local_sources(brief: str, port: int, real_images: bool,
                   upload_required: bool, feedback: str = "") -> tuple[str, str]:
    project = _brief_project(brief)
    items = _brief_items(brief, project)
    theme = _theme_from_feedback(feedback)
    two_views = _two_views_from_feedback(feedback)
    items_json = json.dumps(items, ensure_ascii=False)
    app_source = (LOCAL_APP_TEMPLATE
                  .replace("__PROJECT__", json.dumps(project, ensure_ascii=False))
                  .replace("__ITEMS__", items_json)
                  .replace("__PORT__", str(port))
                  .replace("__UPLOAD__", "True" if upload_required else "False"))
    upload_html = ('<input id="file" type="file" accept="image/*">'
                   '<button id="upload">上传图片</button>') if upload_required else ""
    upload_js = '''
const fileInput=document.getElementById('file');
if(fileInput){document.getElementById('upload').onclick=async()=>{
  const btn=document.getElementById('upload');btn.disabled=true;
  try{
    if(!fileInput.files.length)throw Error('请先选择图片');
    const fd=new FormData();fd.append('file',fileInput.files[0]);
    const res=await fetch('/api/upload',{method:'POST',body:fd});
    const data=await res.json();if(!res.ok)throw Error(data.error||'上传失败');
    const preview=document.createElement('img');preview.src=data.url;preview.alt='上传预览';preview.style.maxWidth='160px';
    document.querySelector('.panel').appendChild(preview);
  }catch(e){alert('上传失败：'+e.message);}finally{btn.disabled=false;}
};}
''' if upload_required else ""
    app_back = '<button id="backLanding" style="margin-bottom:12px">← 返回入口页</button>' if two_views else ""
    view_js = '''
document.getElementById('enterApp').onclick=()=>{document.getElementById('landing').style.display='none';document.getElementById('app').style.display='block';window.scrollTo(0,0);};
document.getElementById('backLanding').onclick=()=>{document.getElementById('app').style.display='none';document.getElementById('landing').style.display='block';window.scrollTo(0,0);};
''' if two_views else ""
    index_source = (LOCAL_INDEX_TEMPLATE
                    .replace("__PROJECT__", html.escape(project))
                    .replace("__ITEMS_JSON__", items_json)
                    .replace("__PORT__", str(port))
                    .replace("__UPLOAD__", "true" if upload_required else "false")
                    .replace("__UPLOAD_HTML__", upload_html)
                    .replace("__UPLOAD_JS__", upload_js)
                    .replace("__VIEW_JS__", view_js)
                    .replace("__APP_BACK__", app_back)
                    .replace("__LANDING_DISPLAY__", "block" if two_views else "none")
                    .replace("__APP_DISPLAY__", "none" if two_views else "block")
                    .replace("__HERO_EMOJI__", theme["emoji"])
                    .replace("__MAIN__", theme["main"])
                    .replace("__DARK__", theme["dark"])
                    .replace("__BG__", theme["bg"])
                    .replace("__LINE__", theme["line"])
                    .replace("__MUTED__", theme["muted"])
                    .replace("__IMAGE_URL__", LOCAL_REAL_IMAGE_URL if real_images else LOCAL_SVG_IMAGE))
    return app_source, index_source


def _archive_deliverable_version(root: Path, names: tuple[str, ...],
                                 previous: dict[str, Any]) -> None:
    versions_dir = root / "versions"
    versions_dir.mkdir(exist_ok=True)
    existing = [d for d in versions_dir.iterdir()
                if d.is_dir() and d.name.startswith("v") and d.name[1:].isdigit()]
    next_no = max([int(d.name[1:]) for d in existing], default=0) + 1
    vdir = versions_dir / f"v{next_no}"
    vdir.mkdir(exist_ok=True)
    for name in names:
        src = root / name
        if src.is_file():
            (vdir / name).write_bytes(src.read_bytes())
    (vdir / "manifest.json").write_text(
        json.dumps(previous, ensure_ascii=False, indent=2), encoding="utf-8")


def _build_local_deliverable(trial: dict[str, Any], brief: str, project: str,
                             port: int, root: Path, names: tuple[str, ...],
                             feedback: str, reason: str) -> dict[str, Any]:
    real_images = wants_real_images(brief)
    upload_required = needs_upload(brief, "", "")
    app_source, index_source = _local_sources(brief, port, real_images, upload_required, feedback)
    marker = root / "manifest.json"
    if feedback.strip() and marker.is_file():
        _archive_deliverable_version(root, names, json.loads(marker.read_text(encoding="utf-8")))
    (root / "app.py").write_text(app_source, encoding="utf-8")
    (root / "index.html").write_text(index_source, encoding="utf-8")
    (root / "README.md").write_text(_readme(project, app_source, port), encoding="utf-8")
    smoke = smoke_test(root, port, brief=brief, require_real_images=real_images)
    (root / "smoke.json").write_text(json.dumps(smoke, ensure_ascii=False, indent=2), encoding="utf-8")
    if not smoke.get("ok"):
        raise ValueError("本地规则补跑交付物未通过 smoke：" + str(smoke.get("error")))
    manifest = {
        "ok": True,
        "trial_id": str(trial.get("id", "")),
        "project": project,
        "mode": "local-fallback",
        "files": list(names),
        "port": port,
        "run": "python app.py",
        "url": f"http://127.0.0.1:{port}/",
        "brief": brief,
        "smoke": smoke,
        "feedback": reason + ("；用户意见：" + feedback.strip() if feedback.strip() else ""),
        "current_version": "current",
    }
    marker.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.S)
    if fence:
        cleaned = fence.group(1)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("模型未返回 JSON 对象")
    data = json.loads(cleaned[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("模型返回的不是对象")
    return data


def _normalize_payload(payload: Any, required: tuple[str, ...]) -> dict[str, Any]:
    """AIClient.call_json 已解析外层 JSON，这里只兼容字符串回落。"""
    data = dict(payload) if isinstance(payload, Mapping) else _extract_json(str(payload))
    for key in required:
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"模型产物缺少 {key}")
    return data


def _delivery_max_tokens() -> int:
    """完整前后端产物远超普通代码补丁，单独放宽输出额度。"""
    try:
        value = int(os.environ.get("P6_DELIVERY_MAX_TOKENS", "32768"))
    except (TypeError, ValueError):
        value = 32768
    return max(4096, value)


def _call_field(client: AIClient, field: str, system: str, prompt: str) -> str:
    _, payload = client.call_json(
        "developer", prompt, system=system, timeout_s=240,
        max_tokens=_delivery_max_tokens())
    return _normalize_payload(payload, (field,))[field]


_API_CONFIG_PATTERNS = (
    re.compile(r"[\"']/api/config[\"']"),
    re.compile(r"[\(\[]\s*[\"']api[\"']\s*,\s*[\"']config[\"']"),
    re.compile(r"[\"']api[\"']\s*,\s*[\"']config[\"']"),
)


def _mentions_api_config(code: str) -> bool:
    """识别 /api/config 的多种写法：字面量路径，或按路径分段比较（如 ["api", "config"]）。"""
    return any(pattern.search(code) for pattern in _API_CONFIG_PATTERNS)


def _validate_backend(app_py: str) -> None:
    if "ThreadingHTTPServer" not in app_py or "__main__" not in app_py:
        raise ValueError("生成的服务端不是可独立运行的 ThreadingHTTPServer 程序")
    if not _mentions_api_config(app_py):
        raise ValueError("生成的服务端缺少 /api/config 接口")
    if "index.html" not in app_py:
        raise ValueError("生成的服务端没有读取同目录 index.html")
    try:
        ast.parse(app_py)
    except SyntaxError as exc:
        raise ValueError(f"生成的 app.py 语法错误：{exc.msg}") from exc


def _wants_game_canvas(brief: str, project: str = "") -> bool:
    """识别需要实时 2D 渲染与键盘操作的游戏类项目，避免套用管理后台模板。"""
    text = (brief + " " + project).lower()
    keywords = ("游戏", "闯关", "双人", "关卡", "角色", "渲染", "2d", "canvas", "game", "platformer")
    return sum(1 for k in keywords if k in text) >= 2


def _validate_frontend(index_html: str, *, require_real_images: bool = False,
                       require_canvas: bool = False) -> None:
    if "<html" not in index_html.lower() or "<style" not in index_html.lower():
        raise ValueError("生成的前端不是完整的独立页面")
    if "<script" not in index_html.lower() or "fetch(" not in index_html:
        raise ValueError("生成的前端没有调用后端接口")
    if require_canvas:
        lower = index_html.lower()
        if "<canvas" not in lower or "keydown" not in lower or "requestanimationframe" not in lower:
            raise ValueError("游戏类前端缺少 <canvas> 2D 实时渲染、键盘控制或 requestAnimationFrame 主循环")
    # 交互完整性门禁：避免生成"看起来能点、实际没反馈"的页面（如认领提交后无任何提示）
    feedback_signals = ("catch(", ".error", "错误", "失败", "提示")
    if not any(signal in index_html for signal in feedback_signals):
        raise ValueError("生成的前端缺少请求失败提示，请要求模型补齐错误反馈")
    if "disabled" not in index_html:
        raise ValueError("生成的前端没有请求期间的按钮禁用态，容易重复提交")
    refresh_signals = ("loadItems(", "load", "reload", "refresh", "location.reload")
    if not any(signal in index_html for signal in refresh_signals):
        raise ValueError("生成的前端在提交成功后没有刷新列表，状态变更不可见")
    if require_real_images:
        if not re.search(r"https?://", index_html):
            raise ValueError("真实图片项目缺少 https 图片 URL")
        if "onerror" not in index_html.lower():
            raise ValueError("真实图片项目缺少远程图片加载失败的 onerror 回退")


def _brief_from_trial(trial: dict[str, Any]) -> str:
    snapshot = trial.get("version", {}).get("snapshot", {})
    brief = snapshot.get("review_brief") or {}
    tasks = snapshot.get("tasks", [])
    lines = [
        "项目名称：" + str(brief.get("project_name") or snapshot.get("name") or "生成的应用"),
        "项目目标：" + str(brief.get("goal") or snapshot.get("name") or ""),
        "目标用户：" + str(brief.get("target_users") or ""),
        "约束：" + str(brief.get("constraints") or ""),
    ]
    for req in brief.get("requirements", []):
        lines.append(
            f"{req.get('requirement_id','')} {req.get('title','')} | 验收：{req.get('acceptance_criteria','')}"
        )
    if not brief.get("requirements"):
        for task in tasks:
            if task.get("role") == "developer":
                lines.append(
                    f"{task.get('task_id','')} {task.get('title','')} | 验收：{str(task.get('acceptance_criteria',''))}"
                )
    return "\n".join(lines)


def _api_paths(app_py: str) -> list[str]:
    paths: list[str] = []
    for path in re.findall(r"[\"'](/api/[^\"']+)[\"']", app_py):
        path = path.split("?", 1)[0]
        if path not in paths:
            paths.append(path)
    return paths or ["/api/config"]


def _allocate_port(trial_id: str) -> int:
    """每个交付物分配独立端口，避免多个生成应用互相抢占同一个端口。"""
    used: set[int] = set()
    if DELIVERABLES_ROOT.is_dir():
        for child in DELIVERABLES_ROOT.iterdir():
            marker = child / "manifest.json"
            if not marker.is_file():
                continue
            try:
                data = json.loads(marker.read_text(encoding="utf-8"))
            except ValueError:
                continue
            port = data.get("port")
            if isinstance(port, int):
                used.add(port)
                continue
            match = re.search(r":(\d+)/", str(data.get("url", "")))
            if match:
                used.add(int(match.group(1)))
    own = DELIVERABLES_ROOT / trial_id / "manifest.json"
    if own.is_file():
        try:
            data = json.loads(own.read_text(encoding="utf-8"))
        except ValueError:
            data = {}
        port = data.get("port")
        if isinstance(port, int):
            return port
    port = PORT_START
    while port in used:
        port += 1
    return port


def _patch_default_port(app_py: str, port: int) -> str:
    patched = re.sub(r"(?m)^(\s*DEFAULT_PORT\s*=\s*)\d+", rf"\g<1>{port}", app_py, count=1)
    patched = re.sub(r"(?m)(add_argument\([^\n]*--port[^\n]*?default\s*=\s*)\d+", rf"\g<1>{port}", patched)
    return patched


def _ensure_cors(app_py: str) -> str:
    if "_p6_enable_cors" in app_py:
        return app_py
    index = app_py.rfind('if __name__ == "__main__":')
    if index < 0:
        index = app_py.rfind("if __name__ == '__main__':")
    if index < 0:
        return app_py.rstrip() + "\n\n\n" + CORS_BLOCK
    return app_py[:index] + CORS_BLOCK + "\n" + app_py[index:]


AUTO_PORT_PATTERN = re.compile(
    r"# --- P6 兼容层：端口被占用时自动顺延.*?\n_p6_enable_auto_port\(\)\n", re.S)


def _ensure_auto_port(app_py: str) -> str:
    cleaned = AUTO_PORT_PATTERN.sub("", app_py)
    index = cleaned.rfind('if __name__ == "__main__":')
    if index < 0:
        index = cleaned.rfind("if __name__ == '__main__':")
    if index < 0:
        return cleaned.rstrip() + "\n\n\n" + AUTO_PORT_BLOCK
    return cleaned[:index] + AUTO_PORT_BLOCK + "\n" + cleaned[index:]


def _ensure_file_fallback(index_html: str, port: int) -> str:
    script = FILE_FALLBACK_TEMPLATE.replace("{port}", str(port))
    # 旧版兼容层缺请求错误横幅；幂等替换，让已生成的交付物刷新后也获得明确反馈。
    if "P6 兼容层" in index_html:
        if "p6-request-banner" in index_html:
            return index_html
        old = re.search(r"<script>\s*/\* P6 兼容层.*?</script>", index_html, re.S)
        if old:
            return index_html[:old.start()] + script + index_html[old.end():]
        return index_html
    lowered = index_html.lower()
    for anchor in ("<head>", "<body"):
        position = lowered.find(anchor)
        if position >= 0:
            cut = lowered.find(">", position) + 1
            return index_html[:cut] + "\n" + script + index_html[cut:]
    return script + index_html


def _readme(project: str, app_py: str, port: int) -> str:
    endpoints = "\n".join(f"- `{path}`" for path in _api_paths(app_py)[:30])
    return f"""# {project}

这是由工作流试运行生成的最小 Web 应用，包含真实可运行的 Python 后端与中文静态前端。

## 文件

- `app.py`：标准库 HTTP 服务，负责页面托管、业务接口与内存状态。
- `index.html`：独立前端页面，通过 `fetch()` 调用后端接口。
- `README.md`：本说明。

## 启动

```bash
cd <当前目录>
python app.py
```

启动后终端会打印实际监听地址，例如 `P6 实际监听地址: http://127.0.0.1:{port}/`。
默认端口是 {port}，若已被占用会自动顺延到下一个可用端口，不需要手动改端口。

## 已生成接口

{endpoints}

## 说明

- 不需要安装第三方依赖。
- 业务数据保存在进程内存中，重启服务后会清空。
- 运行后会在同目录生成 `runtime.json`，记录实际端口、地址与进程号。
- 也可以直接双击 `index.html` 预览，页面会自动请求 http://127.0.0.1:{port}/ ，
  但需要后端已按上面的命令启动。
"""


def _refresh_deliverable(root: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    """补齐端口、跨域与 file:// 兼容层，对已生成的交付物同样生效。"""
    trial_id = str(manifest.get("trial_id") or root.name)
    port = manifest.get("port")
    if not isinstance(port, int):
        port = _allocate_port(trial_id)
    app_py = (root / "app.py").read_text(encoding="utf-8")
    index_html = (root / "index.html").read_text(encoding="utf-8")
    patched_app = _patch_default_port(_ensure_auto_port(_ensure_cors(app_py)), port)
    patched_html = _ensure_file_fallback(index_html, port)
    if patched_app != app_py:
        (root / "app.py").write_text(patched_app, encoding="utf-8")
    if patched_html != index_html:
        (root / "index.html").write_text(patched_html, encoding="utf-8")
    project = str(manifest.get("project") or "生成的应用")
    (root / "README.md").write_text(_readme(project, patched_app, port), encoding="utf-8")
    smoke = smoke_test(root, port, brief=str(manifest.get("brief") or ""))
    manifest.update({
        "ok": smoke["ok"],
        "trial_id": trial_id,
        "project": project,
        "mode": manifest.get("mode", "real"),
        "files": ["app.py", "index.html", "README.md"],
        "port": port,
        "run": "python app.py",
        "url": f"http://127.0.0.1:{port}/",
        "smoke": smoke,
    })
    (root / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def build_deliverable(trial: dict[str, Any], feedback: str = "") -> dict[str, Any]:
    """Generate and persist a runnable app for a completed trial.

    feedback 非空时表示「按意见重新生成」：把用户意见注入生成提示词，
    并把旧版本归档到 versions/vN/，保留可回退的历史。
    """
    trial_id = str(trial.get("id", ""))
    if not trial_id:
        raise ValueError("试运行缺少编号")
    root = DELIVERABLES_ROOT / trial_id
    marker = root / "manifest.json"
    names = ("app.py", "index.html", "README.md")
    if not feedback and marker.is_file() and all((root / name).is_file() for name in names):
        return _refresh_deliverable(root, json.loads(marker.read_text(encoding="utf-8")))

    client = AIClient()
    brief = _brief_from_trial(trial)
    real_images = wants_real_images(brief)
    project = str(trial.get("version", {}).get("snapshot", {}).get("name") or "生成的应用")
    game_canvas = _wants_game_canvas(brief, project)
    port = _allocate_port(trial_id)
    root.mkdir(parents=True, exist_ok=True)

    local_reason = ""
    if client.mode != "real":
        local_reason = "未配置真实模型密钥，已自动使用本地规则补跑"
    elif os.environ.get("P6_DEV_AGENT_AVAILABLE") == "0":
        local_reason = "启动探测判定模型网关不可用，已自动使用本地规则补跑"
    if local_reason:
        return _build_local_deliverable(trial, brief, project, port, root, names,
                                        feedback, local_reason)

    smoke: dict[str, Any] | None = None
    last_problem = ""
    failure_report = ""
    for attempt in range(1, 3):
        retry_note = (
            f"\n\n上一次生成未通过真实冒烟测试，必须修正：{failure_report}\n"
            "请按建议逐项修复，前后端字段名必须完全一致，不要只做语法层面的伪装。"
            if failure_report else ""
        )
        backend_prompt = (
            "请为下面的软件工程项目生成完整可运行的 Python 后端源码。\n"
            + brief
            + f"\n\n默认端口固定为 {port}（DEFAULT_PORT = {port}，argparse 的 --port 默认值同样是 {port}）。"
            + "\n功能必须覆盖上面每条验收条件；接口路径要明确稳定，供下一步生成的前端逐一对接。"
            + retry_note
        )
        try:
            app_py = _call_field(client, "app_py", BACKEND_SYSTEM, backend_prompt)
            app_py = _patch_default_port(app_py, port)
            _validate_backend(app_py)
        except (ValueError, SandboxOutputFormatError) as exc:
            failure_report = f"后端生成失败：{exc}。解决方案：降低产物复杂度，只输出单个合法 JSON 对象与可运行源码。"
            last_problem = str(exc)
            continue
        except Exception as exc:
            if is_model_unavailable_error(exc):
                return _build_local_deliverable(trial, brief, project, port, root, names,
                                                feedback,
                                                "模型网关拒绝或连接失败，已自动使用本地规则补跑：" + str(exc)[:180])
            raise

        frontend_prompt = (
            "请为下面的项目生成完整中文前端页面，并严格对接后端源码里的接口。\n"
            + brief
            + "\n\n后端源码：\n"
            + app_py
            + "\n\n页面必须覆盖后端提供的所有 /api 操作，使用 fetch() 完成真实交互。"
            + "\n前端提交的每个字段名必须与后端读取的字段名逐字一致，尤其是备注类字段。"
            + (
                "\n风格与交互要求（游戏类项目）：必须使用 <canvas> 元素做 2D 实时渲染，通过 requestAnimationFrame 主循环绘制地形、角色、机关和特效，"
                "并通过 keydown/keyup 键盘事件实现双人实时移动与技能释放；打开页面直接进入可玩的游戏画面，"
                "禁止做成管理后台、入口卡片+侧边栏、表格或「点一次按钮移动一格」的形态，禁止用纯状态表代替渲染画面。"
                "可保留紧凑 HUD 显示生命、分数、计时、关卡与操作说明；所有 /api 交互仍用 fetch() 与后端真实对接。"
                if game_canvas else
                "\n风格要求：绿白配色（青绿 #2FA36B 主色、深绿 #173B2C 侧边栏、浅绿白底 #F6FBF8、白卡片），做成入口页+应用内页双层界面，点击入口卡片进入内页（侧边栏导航+卡片网格），界面精致统一，禁止黄色橙色主色。"
            )
            + ("\n" + REMOTE_IMAGE_SYSTEM if real_images else "")
            + (f"\n\n用户对本项目的修改意见（必须认真落实，逐条改进）：\n{feedback}\n请在保持功能完整的前提下按意见调整界面与交互。" if feedback.strip() else "")
            + f"\n后端默认端口是 {port}；请求失败时请用中文提示用户先执行 python app.py --port {port} 再访问后端。"
        )
        try:
            index_html = _call_field(client, "index_html", FRONTEND_SYSTEM, frontend_prompt)
            _validate_frontend(index_html, require_real_images=real_images, require_canvas=game_canvas)
        except (ValueError, SandboxOutputFormatError) as exc:
            failure_report = f"前端生成失败：{exc}。解决方案：减少前端代码量，只输出单个合法 JSON 对象与完整 HTML。"
            last_problem = str(exc)
            continue
        except Exception as exc:
            if is_model_unavailable_error(exc):
                return _build_local_deliverable(trial, brief, project, port, root, names,
                                                feedback,
                                                "模型网关拒绝或连接失败，已自动使用本地规则补跑：" + str(exc)[:180])
            raise
        index_html = _ensure_file_fallback(index_html, port)
        app_py = _ensure_auto_port(_ensure_cors(app_py))

        # 按意见重新生成前，先把当前版本归档到 versions/vN/，保留可回退历史。
        if feedback.strip() and marker.is_file():
            prev = json.loads(marker.read_text(encoding="utf-8"))
            versions_dir = root / "versions"
            versions_dir.mkdir(exist_ok=True)
            existing = [d for d in versions_dir.iterdir()
                        if d.is_dir() and d.name.startswith("v") and d.name[1:].isdigit()]
            next_no = max([int(d.name[1:]) for d in existing], default=0) + 1
            vdir = versions_dir / f"v{next_no}"
            vdir.mkdir(exist_ok=True)
            for name in names:
                src = root / name
                if src.is_file():
                    (vdir / name).write_bytes(src.read_bytes())
            (vdir / "manifest.json").write_text(
                json.dumps(prev, ensure_ascii=False, indent=2), encoding="utf-8")

        (root / "app.py").write_text(app_py, encoding="utf-8")
        (root / "index.html").write_text(index_html, encoding="utf-8")
        (root / "README.md").write_text(
            _readme(project, app_py, port), encoding="utf-8")

        smoke = smoke_test(root, port, brief=brief, require_real_images=real_images)
        if smoke["ok"]:
            break
        last_problem = smoke.get("error") or smoke.get("log") or "接口不可用"
        suggestion = smoke.get("suggestion") or "根据 smoke.json 的 checks 逐项修复后重新生成"
        failure_report = f"问题：{last_problem}。解决方案：{suggestion}"

    if smoke is None:
        smoke = {"ok": False, "stage": "generate", "checks": [],
                 "error": last_problem or "模型未产出可校验的源码",
                 "suggestion": "检查模型连通性与输出额度，或稍后重试"}
        failure_report = f"问题：{smoke['error']}。解决方案：{smoke['suggestion']}"
    (root / "smoke.json").write_text(
        json.dumps(smoke, ensure_ascii=False, indent=2), encoding="utf-8")
    if not smoke["ok"]:
        raise ValueError(
            f"生成的应用两次均未通过，不予交付。{failure_report}"
        )

    manifest = {
        "ok": True,
        "trial_id": trial_id,
        "project": project,
        "mode": client.mode,
        "files": list(names),
        "port": port,
        "run": "python app.py",
        "url": f"http://127.0.0.1:{port}/",
        "brief": brief,
        "smoke": smoke,
        "feedback": feedback.strip(),
        "current_version": "current",
    }
    marker.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def list_versions(trial_id: str) -> list[dict[str, Any]]:
    """列出可回退的历史版本（versions/vN/），按版本号倒序。"""
    root = DELIVERABLES_ROOT / trial_id
    versions_dir = root / "versions"
    out = []
    if not versions_dir.is_dir():
        return out
    for d in versions_dir.iterdir():
        if not (d.is_dir() and d.name.startswith("v") and d.name[1:].isdigit()):
            continue
        marker = d / "manifest.json"
        meta = {}
        if marker.is_file():
            try:
                meta = json.loads(marker.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                meta = {}
        out.append({"version": d.name,
                    "feedback": str(meta.get("feedback") or ""),
                    "files_ok": all((d / n).is_file() for n in ("app.py", "index.html"))})
    out.sort(key=lambda x: int(x["version"][1:]), reverse=True)
    return out


def rollback_deliverable(trial_id: str, version: str) -> dict[str, Any]:
    """把指定历史版本恢复为当前交付物；返回刷新后的 manifest。"""
    import shutil
    root = DELIVERABLES_ROOT / trial_id
    versions_dir = root / "versions"
    if not (version.startswith("v") and version[1:].isdigit()):
        raise ValueError("版本格式无效")
    vdir = versions_dir / version
    if not vdir.is_dir():
        raise ValueError("版本不存在")
    names = ("app.py", "index.html", "README.md")
    if not all((vdir / n).is_file() for n in names):
        raise ValueError("该版本文件不完整，无法回退")
    marker = root / "manifest.json"
    current = json.loads(marker.read_text(encoding="utf-8")) if marker.is_file() else {}
    # 回退前把当前版本也归档，避免回退后丢失较新的产物。
    existing = [d for d in versions_dir.iterdir()
                if d.is_dir() and d.name.startswith("v") and d.name[1:].isdigit()]
    next_no = max([int(d.name[1:]) for d in existing], default=0) + 1
    backup = versions_dir / f"v{next_no}"
    backup.mkdir(exist_ok=True)
    for name in names:
        src = root / name
        if src.is_file():
            shutil.copyfile(src, backup / name)
    (backup / "manifest.json").write_text(
        json.dumps({**current, "feedback": "回退前自动备份"}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    # 恢复目标版本到根目录。
    for name in names:
        shutil.copyfile(vdir / name, root / name)
    vmeta = {}
    vmarker = vdir / "manifest.json"
    if vmarker.is_file():
        try:
            vmeta = json.loads(vmarker.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            vmeta = {}
    current.update({
        "feedback": str(vmeta.get("feedback") or ""),
        "current_version": version,
        "restored_from": version,
    })
    marker.write_text(json.dumps(current, ensure_ascii=False, indent=2), encoding="utf-8")
    current["contents"] = {n: (root / n).read_text(encoding="utf-8")
                           for n in names if (root / n).is_file()}
    return current


def read_deliverable(trial_id: str) -> dict[str, Any] | None:
    root = DELIVERABLES_ROOT / trial_id
    marker = root / "manifest.json"
    if not marker.is_file():
        return None
    manifest = json.loads(marker.read_text(encoding="utf-8"))
    manifest["contents"] = {
        name: (root / name).read_text(encoding="utf-8")
        for name in manifest.get("files", [])
        if (root / name).is_file()
    }
    return manifest
