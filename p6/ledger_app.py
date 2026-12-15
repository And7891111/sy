"""Ledger profile. All state transitions and aggregates are handled on the server."""

from contextlib import closing
import csv
from datetime import date
from io import StringIO
from pathlib import Path
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit

SCHEMA = Path(__file__).with_name("schema.sql")
STATES = {"draft": {"posted"}, "posted": {"void"}, "void": set()}


class InvalidInput(ValueError):
    pass


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise InvalidInput("日期须为 YYYY-MM-DD")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise InvalidInput("日期不存在") from exc


def month(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        raise InvalidInput("月份须为 YYYY-MM")
    return day(value + "-01")[:7]


def csv_value(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


class Ledger:
    def __init__(self, db_path, validated, minimum):
        self.db_path = db_path
        self.validated = validated
        self.minimum = minimum
        with closing(self.connect()) as db:
            db.executescript(SCHEMA.read_text(encoding="utf-8"))

    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def dispatch(self, method, path, body):
        url = urlsplit(path)
        parts = url.path.rstrip("/")
        query = parse_qs(url.query)
        with closing(self.connect()) as db, db:
            try:
                if method != "GET":
                    db.execute("BEGIN IMMEDIATE")
                if parts == "/api/categories":
                    return self.categories(db, method, body)
                if parts == "/api/budgets" and method == "PUT":
                    return self.save_budget(db, body)
                if parts == "/api/entries":
                    return self.entries(db, method, body, query)
                match = re.fullmatch(r"/api/entries/([1-9][0-9]*)", parts)
                if match and method == "PATCH":
                    return self.change_entry(db, int(match[1]), body)
                if parts == "/api/report" and method == "GET":
                    return 200, self.report(db, month(query.get("month", [date.today().isoformat()[:7]])[0]))
                if parts == "/api/export" and method == "GET":
                    return 200, self.export(db, month(query.get("month", [date.today().isoformat()[:7]])[0]))
                if parts == "/api/sample" and method == "POST":
                    return self.seed(db, month(body.get("month")))
            except InvalidInput as exc:
                return 422, {"error": str(exc)}
            except sqlite3.IntegrityError:
                return 409, {"error": "分类编号或名称已经存在"}
        return 404, {"error": "接口不存在"}

    @staticmethod
    def categories(db, method, body):
        if method == "GET":
            return 200, {"items": [dict(row) for row in db.execute("SELECT * FROM categories ORDER BY name")]}
        if method != "POST":
            return 405, {"error": "操作不受支持"}
        code, name = body.get("code"), body.get("name")
        if not isinstance(code, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,23}", code):
            raise InvalidInput("分类编号须为小写字母、数字、下划线或短横线")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 30:
            raise InvalidInput("分类名称须为 1–30 字")
        db.execute("INSERT INTO categories VALUES (?,?)", (code, name.strip()))
        return 201, {"code": code, "name": name.strip()}

    @staticmethod
    def known_category(db, code):
        if not isinstance(code, str) or not db.execute("SELECT 1 FROM categories WHERE code=?", (code,)).fetchone():
            raise InvalidInput("分类不存在")
        return code

    def save_budget(self, db, body):
        period = month(body.get("month"))
        code = self.known_category(db, body.get("category"))
        limit = body.get("limit")
        if type(limit) is not int or not 1 <= limit <= 100_000_000:
            raise InvalidInput("预算须为大于零的整分金额")
        db.execute("INSERT INTO budgets VALUES (?,?,?) ON CONFLICT(month, category) "
                   "DO UPDATE SET limit_cents=excluded.limit_cents", (period, code, limit))
        return 200, {"month": period, "category": code, "limit": limit}

    def entry_values(self, db, body):
        amount = body.get("amount")
        if type(amount) is not int or not 0 <= amount <= 100_000_000 or (
            "amount" in self.validated and amount < self.minimum
        ):
            raise InvalidInput("金额不符合入账规则")
        note = body.get("note", "")
        if not isinstance(note, str) or len(note) > 160:
            raise InvalidInput("备注最多 160 字")
        return amount, self.known_category(db, body.get("category")), day(body.get("date")), note.strip()

    def entries(self, db, method, body, query):
        if method == "POST":
            the_id = db.execute("INSERT INTO transactions(amount,category,occurred_on,note,state) "
                                "VALUES (?,?,?,?,'draft')", self.entry_values(db, body)).lastrowid
            return 201, {"id": the_id, "state": "draft"}
        if method != "GET":
            return 405, {"error": "操作不受支持"}
        clauses, params = [], []
        for key, column in (("month", "substr(occurred_on,1,7)"), ("category", "category"), ("state", "state")):
            if key in query:
                value = query[key][0]
                clauses.append(column + "=?")
                params.append(month(value) if key == "month" else value)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        data = db.execute("SELECT * FROM transactions" + where + " ORDER BY occurred_on DESC,id DESC", params)
        return 200, {"items": [dict(row) for row in data]}

    def change_entry(self, db, item, body):
        row = db.execute("SELECT * FROM transactions WHERE id=?", (item,)).fetchone()
        if row is None:
            return 404, {"error": "账目不存在"}
        if "state" in body:
            state = body["state"]
            if not isinstance(state, str) or state not in STATES[row["state"]] or len(body) != 1:
                return 409, {"error": "仅允许草稿入账或已入账作废"}
            db.execute("UPDATE transactions SET state=? WHERE id=?", (state, item))
            return 200, {"id": item, "state": state}
        if row["state"] != "draft":
            return 409, {"error": "已入账或作废的账目不能编辑"}
        original = {"amount": row["amount"], "category": row["category"], "date": row["occurred_on"], "note": row["note"]}
        db.execute("UPDATE transactions SET amount=?,category=?,occurred_on=?,note=? WHERE id=?",
                   (*self.entry_values(db, {**original, **body}), item))
        return 200, {"id": item, "state": "draft"}

    @staticmethod
    def report(db, period):
        data = db.execute("""
            SELECT c.code AS category, c.name, b.limit_cents AS budget,
                   COALESCE(SUM(t.amount),0) AS spent
            FROM categories c
            LEFT JOIN budgets b ON b.category=c.code AND b.month=?
            LEFT JOIN transactions t ON t.category=c.code AND substr(t.occurred_on,1,7)=? AND t.state='posted'
            GROUP BY c.code, c.name, b.limit_cents ORDER BY c.code
        """, (period, period))
        rows = [dict(row) for row in data]
        for row in rows:
            row["remaining"] = row["budget"] - row["spent"] if row["budget"] is not None else None
            row["over"] = row["remaining"] is not None and row["remaining"] < 0
        return {"month": period, "spent": sum(row["spent"] for row in rows), "categories": rows}

    @staticmethod
    def export(db, period):
        csv_file = StringIO(newline="")
        writer = csv.writer(csv_file)
        writer.writerow(("日期", "分类", "金额（分）", "备注"))
        rows = db.execute("SELECT t.occurred_on,c.name,t.amount,t.note FROM transactions t "
                          "JOIN categories c ON c.code=t.category WHERE substr(t.occurred_on,1,7)=? "
                          "AND t.state='posted' ORDER BY t.occurred_on,t.id", (period,))
        writer.writerows(tuple(csv_value(value) for value in row) for row in rows)
        return {"filename": "ledger-" + period + ".csv", "content": csv_file.getvalue()}

    @staticmethod
    def seed(db, period):
        marker = db.execute("INSERT OR IGNORE INTO ledger_meta VALUES (?)", ("demo:" + period,))
        if not marker.rowcount:
            return 200, {"created": 0}
        samples = [("demo_food", "日常餐饮", 160000, 42000), ("demo_travel", "交通出行", 50000, 56300),
                   ("demo_home", "居家支出", 240000, 185000), ("demo_study", "学习资料", 35000, 12800)]
        for index, (code, name, limit, amount) in enumerate(samples, 1):
            if not db.execute("SELECT 1 FROM categories WHERE code=?", (code,)).fetchone():
                candidate = name
                suffix = 1
                while db.execute("SELECT 1 FROM categories WHERE name=?", (candidate,)).fetchone():
                    candidate = f"{name}（示例 {suffix}）"
                    suffix += 1
                db.execute("INSERT INTO categories VALUES (?,?)", (code, candidate))
            db.execute("INSERT OR IGNORE INTO budgets VALUES (?,?,?)", (period, code, limit))
            db.execute("INSERT INTO transactions(amount,category,occurred_on,note,state) VALUES (?,?,?,?,?)",
                       (amount, code, period + f"-{index+4:02d}", "示例账目", "posted"))
        db.execute("INSERT INTO transactions(amount,category,occurred_on,note,state) VALUES (?,?,?,?,?)",
                   (3200, "demo_food", period + "-09", "待核对订单", "draft"))
        return 201, {"created": 5}
