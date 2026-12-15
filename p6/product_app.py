"""Standalone product runtime copied into verified delivery bundles."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import RLock
from urllib.parse import unquote


class App:
    def __init__(self):
        self.records = {}
        self.favorites = set()
        self.position = 2
        self.oil = 3
        self.lock = RLock()

    def dispatch(self, method, path, body=None):
        body = body or {}
        with self.lock:
            return self.route(method, path, body)

    def route(self, method, path, body):
        if MODE == "game":
            if method == "POST" and path == "/api/reset":
                self.position, self.oil = 2, 3
            elif method == "POST" and path == "/api/move":
                dt = body.get("move")
                if type(dt) is not int or dt not in (-1, 0, 1):
                    return 422, {"error": "move must be -1, 0 or 1"}
                if self.oil:
                    self.position = max(0, min(4, self.position + dt))
                    self.oil -= 1
            elif method != "GET" or path != "/api/state":
                return 404, {"error": "route not found"}
            return 200, {"position": self.position, "oil": self.oil,
                         "state": "playing" if self.oil else "ended"}

        base = "/api/" + RESOURCE
        if method == "GET" and path == base:
            records = list(self.records.values())
            if MODE == "community":
                return 200, [record for record in records if record["published"]]
            if MODE == "chat":
                records = sorted(records, key=lambda row: (row["room"], row["time"], row["id"]))
            return 200, records
        if MODE == "community" and method == "POST" and path == "/api/favorites":
            post, user = body.get("post"), body.get("user")
            if not isinstance(post, str) or not isinstance(user, str) or not user.strip():
                return 422, {"error": "post and user are required"}
            if post not in self.records or not self.records[post]["published"]:
                return 404, {"error": "published post not found"}
            self.favorites.add((user, post))
            return 200, {"count": sum(favorite[1] == post for favorite in self.favorites)}
        if not path.startswith(base + "/") and path != base:
            return 404, {"error": "route not found"}
        if method == "DELETE" and path.startswith(base + "/") and MODE == "crud":
            key = unquote(path[len(base) + 1:])
            return (200, {"id": key}) if self.records.pop(key, None) else (404, {"error": "not found"})
        if method != "POST" or path != base:
            return 404, {"error": "route not found"}

        record_id = body.get("id")
        if not isinstance(record_id, str) or not 0 < len(record_id.strip()) <= 80 or "/" in record_id:
            return 422, {"error": "a valid id is required"}
        if MODE == "chat":
            room, timestamp = body.get("room"), body.get("time")
            if not isinstance(room, str) or not room.strip() or type(timestamp) is not int:
                return 422, {"error": "room and integer time are required"}
            key = (room, record_id)
            saved = self.records.setdefault(key, {"id": record_id, "room": room,
                                                  "time": timestamp, "text": str(body.get("text", ""))})
            return 200, saved
        if MODE == "community":
            published = body.get("published", False)
            if type(published) is not bool:
                return 422, {"error": "published must be boolean"}
            self.records[record_id] = {"id": record_id, "title": str(body.get("title", "")),
                                       "published": published}
        else:
            self.records[record_id] = {"id": record_id, "value": body.get("value")}
        return 200, self.records[record_id]


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, content, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        def request(self):
            path = self.path.split("?", 1)[0]
            if self.command == "GET" and path == "/":
                return self.reply(200, Path(__file__).with_name("index.html").read_bytes(),
                                  "text/html; charset=utf-8")
            if self.command == "GET" and path == "/api/config":
                return self.json_reply(200, {"mode": MODE, "title": TITLE, "resource": RESOURCE})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 <= size <= 16384:
                    raise ValueError()
                body = json.loads(self.rfile.read(size)) if size else {}
                if not isinstance(body, dict):
                    raise ValueError()
            except (ValueError, UnicodeDecodeError):
                return self.json_reply(400, {"error": "invalid JSON request"})
            return self.json_reply(*app.dispatch(self.command, path, body))

        def json_reply(self, status, payload):
            return self.reply(status, json.dumps(payload, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        do_GET = do_POST = do_DELETE = request

    return Handler


class LocalRequest:
    """Exercise the actual HTTP handler without binding a verification port."""

    def __init__(self):
        self.handler = make_handler(App())

    def request(self, method, path, body=None):
        contents = json.dumps(body).encode() if body is not None else b""
        header = f"{method} {path} HTTP/1.0\r\nContent-Length: {len(contents)}\r\n\r\n"
        incoming, outgoing = BytesIO(header.encode() + contents), BytesIO()

        class Connection:
            def makefile(self, *args):
                return incoming

            def sendall(self, data):
                outgoing.write(data)

        self.handler.log_message = lambda *args: None
        self.handler(Connection(), ("127.0.0.1", 0), None)
        head, data = outgoing.getvalue().split(b"\r\n\r\n", 1)
        return int(head.split()[1]), json.loads(data) if b"application/json" in head else data


def check_rows(fixture):
    call = LocalRequest().request
    base = "/api/" + RESOURCE
    if MODE == "chat":
        messages = [{"room": "A", "id": "2", "time": 2}, {"room": "A", "id": "1", "time": 1}]
        for message in [*messages, messages[1]]:
            call("POST", base, message)
        _, actual = call("GET", base)
        cases = [("message idempotency", len(actual), 2), ("message order", [item["id"] for item in actual], ["1", "2"])]
    elif MODE == "community":
        call("POST", base, {"id": "note", "published": True})
        call("POST", base, {"id": "draft", "published": fixture == "draft-visible"})
        _, feed = call("GET", base)
        for _ in range(2):
            _, count = call("POST", "/api/favorites", {"post": "note", "user": "ann"})
        cases = [("draft visibility", [item["id"] for item in feed], ["note"]),
                 ("favorite idempotency", count["count"], 1)]
    elif MODE == "game":
        for _ in range(3):
            _, ended = call("POST", "/api/move", {"move": 1})
        _, restart = call("POST", "/api/reset")
        cases = [("movement bounds", ended["position"], 4),
                 ("oil depletion and restart", [ended["state"], list(restart.values())], ["ended", [2, 3, "playing"]])]
    else:
        stored = {"id": "sample", "value": {"verified": True}}
        invalid, _ = call("POST", base, {})
        call("POST", base, stored)
        _, listed = call("GET", base)
        call("DELETE", base + "/sample")
        _, remaining = call("GET", base)
        cases = [("create and list", listed, [stored]), ("delete", remaining, []), ("input validation", invalid, 422)]
    page_status, page = call("GET", "/")
    config_status, config = call("GET", "/api/config")
    cases.append(("product page and configuration", [page_status, b"<main>" in page, config_status, config["mode"]],
                  [200, True, 200, MODE]))
    return [{"name": name, "actual": actual, "expected": expected, "passed": actual == expected}
            for name, actual, expected in cases]


def main():
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument("--port", type=int, default=3100)
    parser.add_argument("--verify", choices=("normal", "draft-visible"))
    args = parser.parse_args()
    if args.verify:
        report = check_rows(args.verify)
        print(json.dumps(report))
        return 0 if all(check["passed"] for check in report) else 1
    with ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(App())) as server:
        print(f"http://127.0.0.1:{args.port}/", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    raise SystemExit(main())
