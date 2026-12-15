"""Independent QA role, using the existing P4 OpenAI-compatible gateway."""

import json


def propose_acceptances(requirements, gateway):
    """Return candidate criteria, not a test result or automatic approval."""
    if not requirements or any(not k.strip() or not v.strip() for k,v in requirements.items()):
        raise ValueError("Requirements must have nonempty IDs and descriptions")
    if gateway.mode != "real":
        raise ValueError("Configure the team model gateway for AI review")
    raw = gateway.complete(
        "你是独立测试质量评审者。仅依据输入需求，给出正常路径、边界情况和异常情况的可执行验收建议。"
        "不要声称已执行任何测试。输出 JSON 对象，键 proposals 为对象数组，每项含 requirement_id、"
        "normal_case、boundary_case、failure_case；questions 为待澄清的字符串数组。",
        json.dumps(requirements, ensure_ascii=False))
    payload = json.loads(raw)
    if not isinstance(payload, dict) or not isinstance(payload.get("proposals"), list) or not isinstance(payload.get("questions"), list):
        raise ValueError("Invalid review format")
    seen = set()
    for item in payload["proposals"]:
        if not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k].strip()
            for k in ("requirement_id","normal_case","boundary_case","failure_case")):
            raise ValueError("Incomplete acceptance proposal")
        rid = item["requirement_id"]
        if rid not in requirements or rid in seen:
            raise ValueError("Unknown or duplicate requirement ID")
        seen.add(rid)
    if seen != set(requirements) or any(not isinstance(q, str) or not q.strip() for q in payload["questions"]):
        raise ValueError("Incomplete review")
    return {"status": "PROPOSED", "reviewer": "p3-quality", **payload}
