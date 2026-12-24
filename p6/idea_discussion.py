"""Turn a short idea into a reviewed requirement baseline and Design Spec."""

from concurrent.futures import CancelledError, ThreadPoolExecutor, as_completed
from dataclasses import asdict
import json
from threading import Thread
from uuid import uuid4

from orchestrator.architecture.service import ArchitectureDesignService
from orchestrator.decomposer.requirement import ProductAgent
from orchestrator.decomposer.spec import parse_confirmed_spec
from orchestrator.sandbox.ai_client import AIClient, AIConfig
from orchestrator.sandbox.exceptions import SandboxError, SandboxOutputFormatError

from .final_workflow import _prd, build_spec
from .engineering_contract import acceptance_cases, propose_contract, validate_contract
from .workflow_trials import encode, now


ROLES = {
    "pm": "梳理用户目标、第一期范围和明确排除项",
    "architect": "找出关键数据与接口边界，提出最小技术方案",
    "developer": "识别实现依赖、成本和第一期可落地的取舍",
    "tester": "写出可观察的验收结果和具体边界用例",
    "ux": "梳理用户首次进入到完成目标的最短路径和反馈",
}
REVIEW_PAIRS = (("tester", "pm"), ("developer", "architect"), ("ux", "developer"))
ROLE_NAMES = {"pm": "产品", "architect": "架构", "developer": "开发", "tester": "测试", "ux": "体验"}
STAGE_NAMES = {"PROPOSING": "独立提案", "CRITIQUING": "交叉互评", "SYNTHESIZING": "需求汇总"}


class DiscussionFormatError(ValueError):
    """A validation error that can be displayed without exposing model output."""


def _failure_hint(exc):
    if isinstance(exc, SandboxError):
        status = exc.details.get("status_code")
        hints = {401: "密钥被服务商拒绝", 402: "服务商账户余额不足", 404: "模型或接口不存在",
                 429: "服务商限流，请稍后重试"}
        if type(status) is int:
            return f"HTTP {status}，{hints.get(status, '服务商拒绝请求或服务暂不可用')}"
        if exc.code == "AGENT_TIMEOUT":
            return "等待模型响应超时或网络连接失败"
        if exc.code == "AGENT_OUTPUT_FORMAT_INVALID":
            if exc.details.get("finish_reason") == "length":
                return "模型输出达到长度上限，JSON 被截断"
            return "模型未返回完整有效的 JSON"
        return "模型调用失败"
    if isinstance(exc, DiscussionFormatError):
        return f"模型回复格式不符合要求（{exc}）"
    return "讨论结果未通过校验"


def _text(value, label, maximum=240):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
        raise DiscussionFormatError(f"{label}须为 1–{maximum} 字的非空文本")
    return value.strip()


def _items(value, minimum=1, maximum=4, label="讨论条目"):
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise DiscussionFormatError(f"{label}须提供 {minimum}–{maximum} 条")
    return [_text(item, label) for item in value]


def _proposal_points(data):
    """Accept equivalent proposal shapes while retaining the same text-only contract."""
    point_keys = ("scope", "points", "suggestions", "proposals", "recommendations",
                  "requirements", "建议", "方案")
    if not any(key in data for key in point_keys) and isinstance(data.get("proposal"), dict):
        data = data["proposal"]
    points = next((data[key] for key in point_keys if data.get(key) is not None), None)
    if not isinstance(points, list):
        raise DiscussionFormatError("独立提案的 scope 字段须为建议数组")

    normalized = []
    for item in points:
        if isinstance(item, dict):
            item = next((item[key] for key in ("text", "suggestion", "description", "title")
                         if isinstance(item.get(key), str) and item[key].strip()), None)
        if isinstance(item, str) and item.strip():
            point = item.strip()
            normalized.append(point if len(point) <= 240 else point[:239] + "…")
    return _items(normalized[:4], 2, label="独立提案建议")


def _critique_fields(data):
    return {"concern": _text(data.get("concern"), "质疑"),
            "suggestion": _text(data.get("suggestion"), "建议")}


def _consensus_fields(outcome):
    requirements = outcome.get("requirements")
    if not isinstance(requirements, list) or not 2 <= len(requirements) <= 6 or not all(
        isinstance(item, dict) for item in requirements
    ):
        raise DiscussionFormatError("requirements 须包含 2–6 条需求，每条提供 title 和 acceptance")
    def _req(item):
        row = {"title": _text(item.get("title"), "需求名称"),
               "acceptance": _text(item.get("acceptance"), "验收条件")}
        rid = str(item.get("requirement_id") or "").strip()
        aid = str(item.get("acceptance_id") or "").strip()
        if rid:
            row["requirement_id"] = rid[:40]
        if aid:
            row["acceptance_id"] = aid[:40]
        return row
    questions = _items(outcome.get("open_questions"), 0, 8, "待澄清问题")
    recommendations = _items(outcome.get("recommendations"), 0, 8, "推荐方案")
    # 推荐方案按问题数补齐，保证与 open_questions 一一对应
    default_rec = "按当前讨论结论处理：采用一期最小范围，未确认的扩展留待下一版；不引入讨论之外的新功能。"
    while len(recommendations) < len(questions):
        recommendations.append(default_rec)
    return {"title": _text(outcome.get("title"), "项目标题", 160)[:100],
            "requirements": [_req(item) for item in requirements],
            "decisions": _items(outcome.get("decisions"), 1, 8, "取舍结论"),
            "open_questions": questions,
            "recommendations": recommendations[:len(questions)]}


def _apply_feedback(requirements, feedback):
    """按用户意见对上一轮需求做确定性改写；返回 (新需求, 处理说明)。

    支持“删除/去掉/移除/不要 X”“第 N 条/REQ-00N 删除”“增加/补充 X”等常见意图；
    本地规则模式据此改写，在线模式再交给模型精修。始终至少保留 1 条需求。
    """
    import re
    rows = [dict(row) for row in requirements]
    notes = []
    text = (feedback or "").strip()
    if not text:
        return rows, notes
    removal_verbs = ("删除", "去掉", "移除", "不要", "剔除", "删掉", "砍掉")
    has_removal = any(v in text for v in removal_verbs)
    if has_removal:
        drop_idx = set()
        for m in re.finditer(r"REQ-?0*(\d+)", text, re.I):
            drop_idx.add(int(m.group(1)) - 1)
        cn = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
        for m in re.finditer(r"第\s*([0-9一二三四五六]+)\s*条", text):
            token = m.group(1)
            n = int(token) if token.isdigit() else cn.get(token)
            if n:
                drop_idx.add(n - 1)
        for keyword in re.split(r"[，,。；;、\s]+", text):
            keyword = keyword.strip()
            for verb in removal_verbs:
                keyword = keyword.replace(verb, "")
            keyword = keyword.strip("：: 的这条该")
            if len(keyword) < 2:
                continue
            for i, row in enumerate(rows):
                if keyword in str(row.get("title") or ""):
                    drop_idx.add(i)
        kept = [row for i, row in enumerate(rows) if i not in drop_idx]
        if kept:
            dropped = [rows[i]["title"] for i in sorted(drop_idx) if i < len(rows)]
            notes.append("按意见移除：" + "、".join(dropped))
            rows = kept
    add_match = re.search(r"(?:增加|补充|新增|再加)[：:]?\s*([\u4e00-\u9fa5A-Za-z0-9]{2,20})", text)
    if add_match:
        title = add_match.group(1)
        used = [int(re.search(r"(\d+)", r.get("requirement_id", "")).group(1))
                for r in rows if re.search(r"(\d+)", r.get("requirement_id", ""))]
        next_no = max(used, default=0) + 1
        rows.append({"requirement_id": f"REQ-{next_no:03d}",
                     "acceptance_id": f"AC-{next_no:03d}",
                     "title": title,
                     "acceptance": f"{title}完成后可观察到明确结果，并有可复现的验收证据。"})
        notes.append("按意见新增：" + title)
    if not notes:
        notes.append("已收到意见，需求范围保持不变；意见已交各角色复核。")
    return rows, notes


def _offline_features(idea):
    if propose_contract(idea).get("profile") == "ledger":
        return [("管理草稿、入账和作废", "草稿能编辑，入账后锁定金额，作废可追踪"),
                ("创建分类并设置月度预算", "分类编号唯一，同一分类每月一条预算"),
                ("查看月报和超预算预警", "草稿和作废不计入，超预算时展示差额"),
                ("导出 CSV", "按月导出已入账记录，保留日期、分类、金额和备注")]
    if any(word in idea for word in ("记账", "账本", "消费", "开支")):
        return [("录入一笔收支", "输入金额与类别后保存，列表显示该条记录；无效金额被拒绝"),
                ("查看本期收支汇总", "给定两条已保存记录，合计等于两条金额之和")]
    if any(word in idea for word in ("聊天", "微信", "私信", "消息")):
        return [("在会话中发送消息", "发送后当前会话出现消息；空消息被拒绝"),
                ("按会话查看历史", "切换会话后仅展示所选会话的消息，按发送顺序排列")]
    if any(word in idea for word in ("社区", "小红书", "帖子", "笔记")):
        return [("保存和发布内容", "草稿只出现在个人列表，发布后才在公开流显示"),
                ("浏览公开内容", "公开流展示已发布内容，点击后可以看到正文")]
    return [(f"完成核心目标：{idea}", f"围绕「{idea}」走完一次主流程，能查看并确认操作结果"),
            ("处理空输入及失败状态", "缺少必需输入时显示具体提示，不记录失败的操作为已完成")]


def _offline_proposal(idea, role):
    first, second, *additional = _offline_features(idea)
    return {
        "pm": [first[0], second[0], *(item[0] for item in additional)],
        "architect": [f"为「{first[0]}」定义校验与结果契约", f"明确「{second[0]}」读取哪些数据"],
        "developer": [f"先实现「{first[0]}」的最小版本", f"完成后再把结果接到「{second[0]}」"],
        "tester": [first[1], second[1], *(item[1] for item in additional)],
        "ux": [f"将「{first[0]}」放在首屏入口", f"操作完成后给出结果与下一步「{second[0]}」"],
    }[role]


class IdeaDiscussions:
    def __init__(self, store):
        self.store = store
        with store.transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS final_discussions (id TEXT PRIMARY KEY, record TEXT NOT NULL)")
            db.execute("""CREATE TABLE IF NOT EXISTS final_project_drafts (
                discussion_id TEXT PRIMARY KEY REFERENCES final_discussions(id),
                revision INTEGER NOT NULL, updated_at TEXT NOT NULL, snapshot TEXT NOT NULL)""")
            for row in db.execute("SELECT id, record FROM final_discussions").fetchall():
                record = json.loads(row["record"])
                if record["status"] in {"PROPOSING", "CRITIQUING", "SYNTHESIZING"}:
                    record.update(status="FAILED", error="服务已重启，请重新发起讨论")
                    self._write(db, record)

    @staticmethod
    def _read(db, key):
        row = db.execute("SELECT record FROM final_discussions WHERE id=?", (key,)).fetchone()
        if not row:
            raise KeyError(key)
        return json.loads(row["record"])

    def get(self, key):
        with self.store.transaction(write=False) as db:
            return self._read(db, key)

    def list_projects(self):
        with self.store.transaction(write=False) as db:
            rows = db.execute("""
                SELECT d.record, p.updated_at AS saved_at
                FROM final_discussions AS d LEFT JOIN final_project_drafts AS p ON d.id=p.discussion_id
                ORDER BY d.rowid DESC
            """).fetchall()
        projects = {}
        for row in rows:
            record = json.loads(row["record"])
            root = record.get("root_id", record["id"])
            if root not in projects:
                projects[root] = {"id": record["id"], "title": (record.get("consensus") or {}).get("title") or record["idea"],
                                  "status": record["status"], "revision": record["revision"],
                                  "saved_at": row["saved_at"], "mode": record["mode"]}
        return list(projects.values())[:100]

    def get_draft(self, key):
        with self.store.transaction(write=False) as db:
            self._read(db, key)
            row = db.execute("SELECT * FROM final_project_drafts WHERE discussion_id=?", (key,)).fetchone()
            if not row:
                return {"revision": 0, "draft": None}
            return {"revision": row["revision"], "saved_at": row["updated_at"], **json.loads(row["snapshot"])}

    def save_draft(self, key, graph, preview, revision):
        if type(revision) is not int or revision < 0:
            raise ValueError("请先读取当前草稿版本")
        with self.store.transaction() as db:
            record = self._read(db, key)
            spec = record.get("spec")
            if record["status"] != "APPROVED" or not spec or graph.get("spec") != spec or (
                graph.get("studio") != "final" or graph.get("graph_id") != f"G-{spec['spec_id']}"
            ):
                raise ValueError("任务图必须来自这个项目当前轮次已确认的 Design Spec")
            row = db.execute("SELECT revision FROM final_project_drafts WHERE discussion_id=?", (key,)).fetchone()
            if (row["revision"] if row else 0) != revision:
                raise ValueError("草稿已在其他页面更新，请重新打开项目再保存")
            snapshot = {"draft": graph, "preview": preview}
            stamp = now()
            db.execute("""INSERT INTO final_project_drafts VALUES (?, ?, ?, ?)
                          ON CONFLICT(discussion_id) DO UPDATE SET revision=excluded.revision,
                          updated_at=excluded.updated_at, snapshot=excluded.snapshot""",
                       (key, revision + 1, stamp, encode(snapshot)))
            return {"revision": revision + 1, "saved_at": stamp}

    @staticmethod
    def _write(db, record):
        db.execute("UPDATE final_discussions SET record=? WHERE id=?", (encode(record), record["id"]))

    def _update(self, record, **changes):
        record.update(changes)
        with self.store.transaction() as db:
            self._write(db, record)

    def start(self, body, previous=None):
        brief = body.get("brief")
        if brief is not None:
            if not isinstance(brief, dict):
                raise ValueError("brief 必须是 JSON 对象")
            rows = brief.get("requirements")
            if not isinstance(rows, list) or not 1 <= len(rows) <= 30:
                raise ValueError("brief 需要 1–30 条需求")
            for row in rows:
                if not isinstance(row, dict) or not str(row.get("title") or "").strip() or not str(row.get("acceptance_criteria") or "").strip():
                    raise ValueError("brief 的需求缺少标题或验收条件")
        idea_text = body.get("idea") or ""
        if not str(idea_text).strip() and isinstance(brief, dict):
            idea_text = str(brief.get("project_name") or "") + "：" + str(brief.get("goal") or "")
        idea = _text(idea_text, "项目想法", 160)
        mode = body.get("mode", "local")
        if mode not in ("local", "model"):
            raise ValueError("未知讨论模式")
        client = None
        if mode == "model":
            config = AIConfig.from_env()
            if not config.api_key:
                raise ValueError("尚未配置 LLM_API_KEY，请先配置或使用本地规则演示")
            client = AIClient(config=config)
        record = {"id": "IDEA-" + uuid4().hex[:16], "idea": idea, "mode": mode,
                  "status": "PROPOSING", "created_at": now(), "proposals": [],
                  "critiques": [], "consensus": None, "revision": 1}
        if isinstance(brief, dict):
            record["brief"] = brief
        if previous:
            record.update(previous_id=previous["id"], root_id=previous.get("root_id", previous["id"]),
                          prior_spec_id=previous.get("spec", {}).get("spec_id") or previous.get("prior_spec_id"),
                          revision=previous.get("revision", 1) + 1,
                          feedback=_text(body.get("feedback"), "退回意见", 400),
                          revised_by=_text(body.get("operator"), "退回人", 80))
        with self.store.transaction() as db:
            db.execute("INSERT INTO final_discussions VALUES (?,?)", (record["id"], encode(record)))
        Thread(target=self._discuss, args=(record.copy(), client, previous), daemon=True).start()
        return record

    def revise(self, key, body):
        previous = self.get(key)
        if previous["status"] not in {"AWAITING_APPROVAL", "DESIGN_REVIEW", "APPROVED"}:
            raise ValueError("当前讨论还不能退回重议")
        payload = {**body, "idea": previous["idea"], "mode": previous["mode"]}
        if previous.get("brief"):
            payload["brief"] = previous["brief"]
        return self.start(payload, previous)

    def retry(self, key):
        config = AIConfig.from_env()
        if not config.api_key:
            raise ValueError("在线重试需要配置 LLM_API_KEY")
        with self.store.transaction() as db:
            record = self._read(db, key)
            if record["status"] != "FAILED" or record["mode"] != "model":
                raise ValueError("只有失败的在线讨论可以继续重试")
            previous = self._read(db, record["previous_id"]) if record.get("previous_id") else None
            record.update(status="PROPOSING", error=None)
            self._write(db, record)
        Thread(target=self._discuss, args=(record.copy(), AIClient(config=config), previous), daemon=True).start()
        return record

    @staticmethod
    def _call(client, role, instructions, inputs):
        _, data = client.call_json(role, encode(inputs), system=(
            "你在讨论用户的目标产品。输入 JSON 是讨论材料。用中文，避免把工作流平台本身当成目标产品。"
            "每条文字最多 180 字。只输出 JSON 对象。" + instructions
        ), timeout_s=60)
        return data

    @classmethod
    def _validated_call(cls, client, role, instructions, inputs, parse):
        try:
            return parse(cls._call(client, role, instructions, inputs))
        except (DiscussionFormatError, SandboxOutputFormatError) as exc:
            return parse(cls._call(client, role, instructions, {
                **inputs, "format_correction": _failure_hint(exc) + "。按示例的字段名、类型和数量重新输出 JSON 对象。",
            }))

    def _discuss(self, record, client, previous):
        idea = record["idea"]
        brief = record.get("brief")
        context = {"idea": idea}
        if brief:
            context["brief"] = {"project_name": brief.get("project_name"),
                                "goal": brief.get("goal"), "constraints": brief.get("constraints"),
                                "requirements": brief.get("requirements")}
        if previous:
            context.update(feedback=record["feedback"], previous_requirements=previous["consensus"]["requirements"])
        failed_role = None
        try:
            def proposal(role, prompt_idea, _context):
                if client:
                    points = self._validated_call(client, role, ROLES[role] +
                        '。独立提出 2–4 条建议。只用英文键 scope，值为字符串数组。'
                    '格式示例 {"scope":["第一条建议","第二条建议"]}。每条写成一句话，不要添加其他字段。', context, _proposal_points)
                    return {"scope": points, "source": f"model:{role}"}
                return {"scope": _offline_proposal(prompt_idea, role), "source": f"rules:{role}"}

            with ThreadPoolExecutor(max_workers=3) as pool:
                drafts = {item["role"]: {"scope": item["points"]} for item in record["proposals"]}
                futures = {pool.submit(proposal, role, idea, {}): role for role in ROLES if role not in drafts}
                errors = []
                for future in as_completed(futures):
                    role = futures[future]
                    try:
                        drafts[role] = future.result()
                    except (SandboxError, ValueError) as exc:
                        errors.append((role, exc))
                        if isinstance(exc, SandboxError) and exc.details.get("status_code") in {401, 402}:
                            for pending in futures:
                                if not pending.done():
                                    pending.cancel()
                    except CancelledError:
                        continue
                if errors:
                    self._update(record, proposals=[{"role": role, "points": list(drafts[role]["scope"])}
                                                    for role in ROLES if role in drafts])
                    failed_role, failure = errors[0]
                    raise failure
            session = ProductAgent(proposal_generator=lambda role, _idea, _context: drafts[role]).start_session(idea)
            proposals = [{"role": item.role, "points": list(item.scope)} for item in session.proposals]
            self._update(record, status="CRITIQUING", proposals=proposals)
            by_role = {item["role"]: item["points"] for item in proposals}

            def critique(pair):
                author, target = pair
                inputs = {**context, "author_proposal": by_role[author], "target_proposal": by_role[target]}
                if client:
                    result = self._validated_call(client, author, "针对对方提案提出一条具体质疑，给出一个改法。"
                        '格式示例 {"concern":"质疑内容","suggestion":"修改建议"}。', inputs, _critique_fields)
                    concern, suggestion = result["concern"], result["suggestion"]
                else:
                    concern, suggestion = {
                        "tester": (f"「{by_role[target][0]}」缺少可观察的通过条件", by_role[author][0]),
                        "developer": (f"「{by_role[target][0]}」可能同时改动多个模块", by_role[author][0]),
                        "ux": (f"「{by_role[target][0]}」完成后，使用者需要知道结果在哪里", by_role[author][1]),
                    }[author]
                return {"author": author, "target": target, "concern": concern, "suggestion": suggestion}

            with ThreadPoolExecutor(max_workers=3) as pool:
                completed = {(item["author"], item["target"]): item for item in record["critiques"]}
                futures = {pool.submit(critique, pair): pair for pair in REVIEW_PAIRS if pair not in completed}
                errors = []
                for future in as_completed(futures):
                    pair = futures[future]
                    try:
                        completed[pair] = future.result()
                    except (SandboxError, ValueError) as exc:
                        errors.append((pair[0], exc))
                critiques = [completed[pair] for pair in REVIEW_PAIRS if pair in completed]
                if errors:
                    self._update(record, critiques=critiques)
                    failed_role, failure = errors[0]
                    raise failure
            self._update(record, status="SYNTHESIZING", critiques=critiques)
            if client:
                failed_role = "pm"
                consensus = self._validated_call(client, "pm",
                    '读取提案和互评，确定一期产品范围。给出 2–6 条具体验收需求，1–8 条取舍结论，'
                    '以及 0–8 条待澄清问题。缺少信息放到 open_questions，不能假装用户已确认。'
                    '每条 open_questions 必须在 recommendations 里给出一条明确、可执行的推荐答案（与问题一一对应、顺序一致），'
                    '便于用户直接采纳；推荐应取一期最小范围、保守稳妥的默认决定。'
                    '格式示例 {"title":"项目名称","requirements":[{"title":"需求一","acceptance":"验收一"},'
                    '{"title":"需求二","acceptance":"验收二"}],"decisions":["取舍结论"],'
                    '"open_questions":["问题一？"],"recommendations":["推荐方案一"]}。',
                    {**context, "proposals": proposals, "critiques": critiques}, _consensus_fields)
            else:
                outcome = {"title": idea, "requirements": [
                    {"title": title, "acceptance": ac} for title, ac in _offline_features(idea)],
                    "decisions": [item["suggestion"] for item in critiques],
                    "open_questions": ["目标用户与一期边界由需求确认人确认，未确认的扩展留待下一版。"],
                    "recommendations": ["按当前需求描述中的目标用户与一期范围执行；未明确写出的扩展功能留待下一版，不纳入本期。"]}
                if previous:
                    outcome["open_questions"].append("本地规则请人工核对退回意见：" + record["feedback"][:200])
                    outcome["recommendations"].append("按退回意见收窄本期范围，仅修正明确提到的问题，其余保持上一版决定。")
                consensus = _consensus_fields(outcome)
            if brief:
                # 讨论基于「项目输入」的需求展开，共识收敛回带 REQ-x / AC-x 编号的需求，
                # 使规格可逐条追溯。重议轮次先按用户意见改写需求，再由各角色复核。
                base = [
                    {"requirement_id": str(row.get("requirement_id") or f"REQ-{i:03d}").strip(),
                     "acceptance_id": str(row.get("acceptance_id") or f"AC-{i:03d}").strip(),
                     "title": str(row.get("title") or "").strip(),
                     "acceptance": str(row.get("acceptance_criteria") or "").strip()}
                    for i, row in enumerate(brief["requirements"], 1)
                    if str(row.get("title") or "").strip()
                ]
                revised_notes = []
                if previous and record.get("feedback"):
                    base, revised_notes = _apply_feedback(base, record["feedback"])
                    if not 1 <= len(base) <= 12:
                        base = base[:12] or base[:1]
                consensus["title"] = str(brief.get("project_name") or consensus.get("title") or idea)
                consensus["requirements"] = base
                consensus.setdefault("decisions", [])
                consensus.setdefault("open_questions", [])
                if revised_notes:
                    consensus["decisions"] = list(consensus["decisions"]) + revised_notes
            self._update(record, status="AWAITING_APPROVAL", consensus=consensus)
        except (SandboxError, ValueError) as exc:
            stage = STAGE_NAMES[record["status"]]
            role = f" / {ROLE_NAMES[failed_role]} Agent" if failed_role else ""
            self._update(record, status="FAILED", error=f"{stage}{role}：{_failure_hint(exc)}。已完成的意见仍可查看。")

    def approve(self, key, body):
        operator = _text(body.get("operator"), "需求确认人", 80)
        clarification = body.get("clarification") or ""
        if clarification:
            clarification = _text(clarification, "澄清答复", 400)
        snapshot = self.get(key)
        if snapshot["status"] in {"DESIGN_REVIEW", "APPROVED"}:
            return snapshot
        if snapshot["status"] != "AWAITING_APPROVAL":
            raise ValueError("请等待多方讨论完成后再确认")
        supported_profile = propose_contract(snapshot["idea"], clarification)
        if snapshot["mode"] == "model":
            config = AIConfig.from_env()
            if not config.api_key:
                raise ValueError("在线架构设计需要配置 LLM_API_KEY")
            try:
                candidates = self._call(AIClient(config=config), "architect",
                    '生成可执行的一期架构契约。输出 {resource:英文小写资源名,fields:[{name:英文小写, label:中文,'
                    ' type:"text"或"integer",minimum:整数}],read:"list"或"sum"或"filter",by:字段名或null}。'
                    'sum 只能使用整数字段，filter 只能使用文本字段。基础资源最先两条需求对应写入与读取。'
                    '账本涉及预算、状态和报表时，可返回 profile:"ledger"，其资源为 entries、字段为 amount 和 category、'
                    'read 为 sum、by 为 amount。'
                    '字段规则必须反映用户澄清。其他需求留给人工验收。', {
                        "idea": snapshot["idea"], "approved_requirements": snapshot["consensus"]["requirements"],
                        "decisions": snapshot["consensus"]["decisions"], "clarification": clarification,
                    })
            except SandboxError as exc:
                raise ValueError("架构 Agent 未返回有效设计，请检查模型配置后重试") from exc
        else:
            candidates = supported_profile
        if supported_profile.get("profile") == "ledger":
            candidates = {**supported_profile, **candidates, "profile": "ledger"}
            try:
                validate_contract(candidates, ["FR-1", "FR-2"])
            except ValueError:
                candidates = supported_profile
        with self.store.transaction() as db:
            record = self._read(db, key)
            if record["status"] in {"DESIGN_REVIEW", "APPROVED"}:
                return record
            if record["status"] != "AWAITING_APPROVAL":
                raise ValueError("请等待多方讨论完成后再确认")
            consensus = record["consensus"]
            agreed = consensus["requirements"]
            result = build_spec({"title": consensus["title"], "requirements": [row["title"] for row in agreed]})
            spec = result["spec"]
            spec["spec_id"] = record.get("prior_spec_id") or "SPEC-" + record.get("root_id", key)
            spec["context"].update(idea=record["idea"], discussion_id=key, discussion_revision=str(record.get("revision", 1)),
                                   accepted_by=operator, discussion_mode=record["mode"], prd_version=f"{record.get('revision', 1)}.0")
            if record.get("previous_id"):
                spec["context"].update(previous_discussion_id=record["previous_id"], review_feedback=record["feedback"])
            for req, stage, accepted in zip(spec["requirements"], spec["stages"], agreed):
                req["description"] = accepted["acceptance"]
                req["source_refs"] = [key]
                stage["acceptance_criteria"] = [accepted["acceptance"]]
                stage["source_refs"] = [key]
            design = ArchitectureDesignService().create_draft(_prd(parse_confirmed_spec(spec)))
            spec["context"].update(design_id=design.design_id, design_version=design.version,
                                   interface_contracts="\n".join(f"{item.name} · {item.contract}" for item in design.interfaces))
            prd = {"id": design.prd_id, "version": design.prd_version, "title": consensus["title"],
                   "idea": record["idea"], "requirements": spec["requirements"],
                   "decisions": consensus["decisions"], "open_questions": consensus["open_questions"]}
            contract = validate_contract(candidates, [item["requirement_id"] for item in prd["requirements"]])
            record.update(status="DESIGN_REVIEW", approved_by=operator, approved_at=now(), prd=prd,
                          draft_spec=spec, design=asdict(design), contract=contract, clarification=clarification)
            self._write(db, record)
            return record

    def confirm_design(self, key, body):
        reviewer = _text(body.get("operator"), "设计确认人", 80)
        with self.store.transaction() as db:
            record = self._read(db, key)
            if record["status"] == "APPROVED":
                return record
            if record["status"] != "DESIGN_REVIEW":
                raise ValueError("先确认需求基线，再评审设计")
            spec = record["draft_spec"]
            contract = validate_contract(body.get("contract"), [item["requirement_id"] for item in spec["requirements"]])
            test_plan = acceptance_cases(contract)
            automated = {item["requirement_id"] for item in test_plan}
            deferred = [item["requirement_id"] for item in spec["requirements"] if item["requirement_id"] not in automated]
            if deferred and body.get("accept_partial") is not True:
                raise ValueError("请明确确认延期的需求，或退回缩小首版范围")
            deferred_stages = {
                stage["stage_id"] for stage in spec["stages"]
                if stage["role"] == "developer" and not automated.intersection(stage["requirement_ids"])
            }
            spec["requirements"] = [req for req in spec["requirements"] if req["requirement_id"] in automated]
            spec["stages"] = [stage for stage in spec["stages"] if stage["stage_id"] not in deferred_stages]
            for req in spec["requirements"]:
                tests = [item for item in test_plan if item["requirement_id"] == req["requirement_id"]]
                if tests:
                    req["acceptance_ids"] = [item["id"] for item in tests]
            for stage in spec["stages"]:
                stage["depends_on"] = [item for item in stage["depends_on"] if item not in deferred_stages]
                stage["requirement_ids"] = [item for item in stage["requirement_ids"] if item in automated]
                related = [item for item in test_plan if item["requirement_id"] in stage["requirement_ids"]]
                stage["acceptance_ids"] = [item["id"] for item in related]
                stage["test_ids"] = [item["id"] for item in related]
            spec["context"].update(engineering_contract=encode(contract), design_reviewer=reviewer,
                                   clarification=record.get("clarification", ""),
                                   deferred_requirements="、".join(deferred),
                                   interface_contracts=(
                                       "GET/POST /api/categories 分类\nPUT /api/budgets 分类月预算\n"
                                       "GET/POST /api/entries 查询与草稿\nPATCH /api/entries/{id} 编辑或变更状态\n"
                                       "GET /api/report 月报\nGET /api/export 导出\nSQLite 持久化"
                                       if contract.get("profile") == "ledger" else
                                       f"POST /api/{contract['resource']} 写入；"
                                       f"GET /api/{contract['resource']} {contract['read']}；SQLite 持久化"))
            review = {"operator": reviewer, "confirmed_at": now(), "automated": sorted(automated),
                      "deferred": deferred}
            record["design"].update(status="CONFIRMED", reviewed_contract=contract, decision=review)
            record.update(status="APPROVED", spec=spec, contract=contract, test_plan=test_plan, design_review=review)
            record.pop("draft_spec", None)
            self._write(db, record)
            return record
