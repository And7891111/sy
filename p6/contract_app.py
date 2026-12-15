"""Standalone contract-driven application shipped by the P4 executor."""

import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import runpy
import sqlite3
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent
CONTRACT = json.loads((ROOT / "contract.json").read_text(encoding="utf-8"))
VALIDATED = runpy.run_path(str(ROOT / "rules.py"))["VALIDATED"]


def create_app(db):
    if CONTRACT.get("profile") == "ledger":
        ledger = runpy.run_path(str(ROOT / "ledger_service.py"))["Ledger"]
        amount = next(field for field in CONTRACT["fields"] if field["name"] == "amount")
        return ledger(db, VALIDATED, amount["minimum"])
    return App(db)


class App:
    def __init__(self, db):
        self.db = db
        with closing(sqlite3.connect(db)) as connection, connection:
            connection.execute("CREATE TABLE IF NOT EXISTS entries (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")

    def dispatch(self, method, path, body):
        url = urlsplit(path)
        if method == "GET" and url.path == "/api/config":
            return 200, CONTRACT
        if url.path != "/api/" + CONTRACT["resource"]:
            return 404, {"error": "接口不存在"}
        with closing(sqlite3.connect(self.db)) as connection, connection:
            if method == "POST":
                row = {}
                for field in CONTRACT["fields"]:
                    key, kind = field["name"], field["type"]
                    value = body.get(key)
                    valid_type = type(value) is int if kind == "integer" else isinstance(value, str)
                    if not valid_type:
                        return 422, {"error": f"{key} 类型无效"}
                    if kind == "text":
                        value = value.strip()
                    size = value if kind == "integer" else len(value)
                    if (key in VALIDATED and size < field["minimum"]) or (kind == "text" and size > 400):
                        return 422, {"error": f"{key} 超出范围"}
                    row[key] = value
                connection.execute("INSERT INTO entries(body) VALUES (?)", (json.dumps(row, ensure_ascii=False),))
                return 201, {"row": row}
            if method == "GET":
                items = [json.loads(row[0]) for row in connection.execute("SELECT body FROM entries ORDER BY id")]
                by = CONTRACT["by"]
                if CONTRACT["read"] == "filter":
                    term = parse_qs(url.query).get("filter", [None])[0]
                    if term is not None:
                        items = [item for item in items if item[by] == term]
                result = {"items": items}
                if CONTRACT["read"] == "sum":
                    result["total"] = sum(item[by] for item in items)
                return 200, result
        return 405, {"error": "方法不受支持"}


def handler_for(app, quiet=False):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            if not quiet:
                super().log_message(*args)

        def exchange(self):
            response_type = "application/json; charset=utf-8"
            if self.command == "GET" and self.path == "/":
                status, content = 200, (ROOT / "index.html").read_bytes()
                response_type = "text/html; charset=utf-8"
            else:
                try:
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 <= size <= 16384:
                        raise ValueError()
                    body = json.loads(self.rfile.read(size)) if size else {}
                    if not isinstance(body, dict):
                        raise ValueError()
                    if self.command == "GET" and urlsplit(self.path).path == "/api/config":
                        status, result = 200, CONTRACT
                    else:
                        status, result = app.dispatch(self.command, self.path, body)
                except (ValueError, UnicodeDecodeError):
                    status, result = 400, {"error": "请发送合法 JSON"}
                content = json.dumps(result, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", response_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        do_GET = do_POST = do_PUT = do_PATCH = exchange

    return Handler


def verify():
    from tempfile import TemporaryDirectory

    checks = json.loads((ROOT / "acceptance.json").read_text(encoding="utf-8"))
    output = []
    with TemporaryDirectory() as folder:
        db = Path(folder) / "verify.sqlite3"
        app = create_app(db)
        for test in checks:
            if test.get("reopen"):
                app = create_app(db)
            payload = json.dumps(test.get("body", {})).encode()
            incoming = BytesIO((f"{test['method']} {test['route']} HTTP/1.0\r\n"
                                f"Content-Length: {len(payload)}\r\n\r\n").encode() + payload)
            outgoing = BytesIO()

            class Connection:
                def makefile(self, *args):
                    return incoming

                def sendall(self, data):
                    outgoing.write(data)

            handler_for(app, quiet=True)(Connection(), ("127.0.0.1", 0), None)
            headers, body = outgoing.getvalue().split(b"\r\n\r\n", 1)
            status, actual = int(headers.split()[1]), json.loads(body)
            passed = status == test["expected_status"] and (test["expected"] is None or actual == test["expected"])
            output.append({"acceptance_id": test["id"], "requirement_id": test["requirement_id"],
                           "name": test["step"], "input": {"route": test["route"], "method": test["method"],
                                                           "body": test.get("body")},
                           "actual": {"status": status, "body": actual},
                           "expected": {"status": test["expected_status"], "body": test["expected"]}, "passed": passed})
    print(json.dumps(output, ensure_ascii=True))
    return 0 if all(item["passed"] for item in output) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3100)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        raise SystemExit(verify())
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(create_app(ROOT / "app.sqlite3"))) as server:
        print(f"http://127.0.0.1:{args.port}/", flush=True)
        server.serve_forever()
