"""Reviewed data and API contracts for runnable workbench projects."""

import json
import re

IDENTIFIER = re.compile(r"[a-z][a-z0-9_]{0,31}\Z")


def validate_contract(raw, requirement_ids):
    if not isinstance(raw, dict) or not isinstance(raw.get("resource"), str) or not IDENTIFIER.fullmatch(raw["resource"]):
        raise ValueError("设计需要合法的资源名，例如 entries 或 messages")
    fields = raw.get("fields")
    if not isinstance(fields, list) or not 1 <= len(fields) <= 8:
        raise ValueError("每个资源需定义 1–8 个字段")
    normalized, seen = [], set()
    for item in fields:
        if not isinstance(item, dict):
            raise ValueError("字段必须为对象")
        name, kind = item.get("name"), item.get("type")
        if not isinstance(name, str) or not IDENTIFIER.fullmatch(name) or name in seen or name == "id":
            raise ValueError("字段名无效、重复或为保留名称 id")
        if kind not in ("text", "integer"):
            raise ValueError("字段类型须为 text 或 integer")
        label = item.get("label", name)
        if not isinstance(label, str) or not label.strip() or len(label) > 40:
            raise ValueError("字段显示名称须为 1–40 字")
        minimum = item.get("minimum", 1 if kind == "text" else 0)
        if type(minimum) is not int or not -10_000_000 <= minimum <= 10_000_000 or (kind == "text" and not 1 <= minimum <= 200):
            raise ValueError("字段最小值无效")
        seen.add(name)
        normalized.append({"name": name, "type": kind, "label": label.strip(), "minimum": minimum})
    read = raw.get("read", "list")
    if read not in ("list", "sum", "filter"):
        raise ValueError("查询能力须为 list、sum 或 filter")
    by = raw.get("by") if read != "list" else None
    if read != "list":
        required_kind = "integer" if read == "sum" else "text"
        if not any(field["name"] == by and field["type"] == required_kind for field in normalized):
            raise ValueError("汇总需指定整数字段，筛选需指定文本字段")
    if len(requirement_ids) < 2:
        raise ValueError("可执行设计至少需要录入和查询两条验收需求")
    result = {"resource": raw["resource"], "fields": normalized, "read": read, "by": by,
              "requirement_ids": list(requirement_ids[:2])}
    if raw.get("profile") == "ledger":
        if result["resource"] != "entries" or {item["name"]: item["type"] for item in normalized} != {
            "amount": "integer", "category": "text"
        } or read != "sum" or by != "amount":
            raise ValueError("预算账本需要 entries、整分金额、文本分类及金额汇总")
        normalized.sort(key=lambda item: item["name"])
        if normalized[0]["minimum"] < 1 or normalized[1]["minimum"] != 1:
            raise ValueError("预算账本金额下限至少为 1 分，分类编号下限为 1 字")
        result.update(profile="ledger", requirement_ids=list(requirement_ids[:4]))
    return result


def propose_contract(idea, clarification=""):
    text = idea + " " + clarification
    if any(term in text for term in ("记账", "收支", "消费", "开支", "账本")):
        is_ledger = any(word in text for word in ("预算", "作废", "报表", "月报"))
        minimum = 0 if any(term in clarification for term in ("允许零金额", "允许 0 金额", "允许0金额")) else 1
        return {"resource": "entries", "fields": [
            {"name": "amount", "type": "integer", "label": "金额（分）", "minimum": 1 if is_ledger else minimum},
            {"name": "category", "type": "text", "label": "类别"}], "read": "sum", "by": "amount",
            **({"profile": "ledger"} if is_ledger else {})}
    if any(term in text for term in ("聊天", "会话", "消息", "微信", "私信")):
        return {"resource": "messages", "fields": [
            {"name": "room", "type": "text", "label": "会话名称"},
            {"name": "text", "type": "text", "label": "消息内容"}], "read": "filter", "by": "room"}
    return {"resource": "records", "fields": [{"name": "text", "type": "text", "label": "内容"}], "read": "list"}


def acceptance_cases(contract):
    if contract.get("profile") == "ledger":
        return ledger_acceptance(contract)
    fields = contract["fields"]
    first = {f["name"]: max(f["minimum"], 1) if f["type"] == "integer" else "a" * f["minimum"] for f in fields}
    second = dict(first)
    if contract["read"] == "filter":
        second[contract["by"]] += "b"
    base = "/api/" + contract["resource"]
    write, read = contract["requirement_ids"]
    field = fields[0]
    wrong = field["minimum"] - 1 if field["type"] == "integer" else ""
    invalid = {**first, field["name"]: wrong}
    results = [
        {"id": "AC-WRITE", "requirement_id": write, "step": "写入有效数据", "method": "POST", "route": base,
         "body": first, "expected_status": 201, "expected": {"row": first}},
        {"id": "AC-BOUNDARY", "requirement_id": write, "step": "拒绝越界或空值", "method": "POST", "route": base,
         "body": invalid, "expected_status": 422, "expected": None},
        {"id": "AC-WRITE-2", "requirement_id": write, "step": "写入另一条记录", "method": "POST", "route": base,
         "body": second, "expected_status": 201, "expected": {"row": second}},
    ]
    expected, query = {"items": [first, second]}, ""
    if contract["read"] == "sum":
        expected["total"] = first[contract["by"]] + second[contract["by"]]
    if contract["read"] == "filter":
        expected["items"] = [first]
        query = "?filter=" + first[contract["by"]]
    results.append({"id": "AC-READ", "requirement_id": read, "step": "按设计读取业务数据", "method": "GET",
                    "route": base + query, "expected_status": 200, "expected": expected})
    return results


def ledger_acceptance(contract):
    ids = contract["requirement_ids"]
    write, budget, report, export = (ids[min(i, len(ids) - 1)] for i in range(4))
    period = "2026-12"
    value = max(1500, next(item["minimum"] for item in contract["fields"] if item["name"] == "amount"))
    minimum = next(item["minimum"] for item in contract["fields"] if item["name"] == "amount")
    row = {"amount": value, "category": "food", "date": period + "-08", "note": "待核对"}
    tests = []

    def check(key, ref, caption, method, route, status, expected=None, body=None, *, reopen=False):
        tests.append({"id": key, "requirement_id": ref, "step": caption, "method": method, "route": route,
                      "expected_status": status, "expected": expected, "body": body or {}, "reopen": reopen})

    def summary(spent):
        return {"month": period, "spent": spent, "categories": [
            {"category": "food", "name": "餐饮", "budget": 1000, "spent": spent,
             "remaining": 1000 - spent, "over": spent > 1000}]}

    check("AC-CATEGORY", budget, "建立预算分类", "POST", "/api/categories", 201,
          {"code": "food", "name": "餐饮"}, {"code": "food", "name": "餐饮"})
    check("AC-CATEGORY-UNIQUE", budget, "重复分类冲突", "POST", "/api/categories", 409, body={"code": "food", "name": "餐饮"})
    check("AC-BUDGET", budget, "保存月度分类预算", "PUT", "/api/budgets", 200,
          {"month": period, "category": "food", "limit": 1000}, {"month": period, "category": "food", "limit": 1000})
    check("AC-REFERENCE", write, "拒绝引用不存在的分类", "POST", "/api/entries", 422, body={**row, "category": "missing"})
    check("AC-DATE", write, "拒绝不存在的日期", "POST", "/api/entries", 422, body={**row, "date": "2026-02-30"})
    check("AC-WRITE", write, "保存草稿", "POST", "/api/entries", 201, {"id": 1, "state": "draft"}, row)
    check("AC-BOUNDARY", write, "金额低于设计下限", "POST", "/api/entries", 422, body={**row, "amount": minimum - 1})
    check("AC-EDIT", write, "草稿可编辑", "PATCH", "/api/entries/1", 200, {"id": 1, "state": "draft"}, {"note": "=1+1"})
    check("AC-DRAFT-EXCLUDED", report, "草稿不进入统计", "GET", "/api/report?month=" + period, 200, summary(0))
    check("AC-POST", write, "确认入账", "PATCH", "/api/entries/1", 200, {"id": 1, "state": "posted"}, {"state": "posted"})
    check("AC-DOUBLE-POST", write, "禁止重复入账", "PATCH", "/api/entries/1", 409, body={"state": "posted"})
    check("AC-POSTED-LOCK", write, "已入账禁止改金额", "PATCH", "/api/entries/1", 409, body={"amount": 2700})
    check("AC-OVER-BUDGET", report, "应用重建后仍可核对超预算", "GET", "/api/report?month=" + period, 200,
          summary(value), reopen=True)
    check("AC-EXPORT", export, "导出已入账 CSV 并处理公式型备注", "GET", "/api/export?month=" + period, 200,
          {"filename": "ledger-" + period + ".csv",
           "content": f"日期,分类,金额（分）,备注\r\n{period}-08,餐饮,{value},'=1+1\r\n"})
    check("AC-VOID", write, "已入账可作废", "PATCH", "/api/entries/1", 200, {"id": 1, "state": "void"}, {"state": "void"})
    check("AC-VOID-RECALCULATE", report, "作废后恢复预算余额", "GET", "/api/report?month=" + period, 200, summary(0))
    return tests


def from_spec(spec):
    encoded = (spec.get("context") or {}).get("engineering_contract")
    if not encoded:
        return None
    try:
        raw = json.loads(encoded)
    except (ValueError, TypeError) as exc:
        raise ValueError("工程契约格式不正确") from exc
    return validate_contract(raw, [item["requirement_id"] for item in spec["requirements"]])
