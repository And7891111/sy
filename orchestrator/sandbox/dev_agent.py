"""P4 开发 Agent：讨论时评估实现难点与依赖，执行时读出代码或补丁。

作业3 要求（P4 第 2 条）：实现开发 Agent，讨论时评估实现难点和依赖，
执行时读取规格与设计并产出代码或补丁。

两种工作形态共用同一个 ``AIClient``（五角色与 PM 共用入口）：
- ``assess()``：需求讨论阶段，对单个任务给出可评审的实现评估
  （难度、工作量、风险、依赖、预计文件、待澄清问题），供五角色交叉质疑；
- ``implement()``：执行阶段，读取规格、设计与返工意见，产出整文件或 unified diff
  补丁，交由隔离工作区落盘。

无密钥时走确定性 mock：产物是可运行的最小实现 + 测试，代码结构固定、
同一任务两次生成完全一致，保证 CI 与演示不依赖外部服务。``mock_defects``
只用于演示"首次验证失败 → 重试"的失败注入，由下方注释说明。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Sequence

from orchestrator.sandbox.ai_client import AIClient, role_profile
from orchestrator.sandbox.exceptions import SandboxOutputFormatError
from orchestrator.sandbox.workspace import RunWorkspace

# 允许产出的文件类型（工作区不是任意写入通道）
ALLOWED_SUFFIXES = {".py", ".js", ".ts", ".md", ".json", ".txt", ".html", ".css", ".sql", ".yml", ".yaml", ".patch", ".diff"}

DOC_ROLES = {"pm", "product", "architect", "ux", "reviewer"}
TEST_ROLES = {"tester", "qa", "quality"}
HIGH_RISK_WORDS = ("安全", "鉴权", "并发", "迁移", "支付", "权限", "加密", "回滚")
SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(task_id: str) -> str:
    slug = SLUG_RE.sub("_", task_id.strip().lower()).strip("_")
    return slug or "task"


def _clip(text: str, limit: int) -> str:
    value = (text or "").strip()
    return value if len(value) <= limit else value[:limit] + "\n…（已截断）"


def _json_object(raw: str) -> Mapping[str, Any]:
    """从模型回复里取 JSON 对象；失败按产物格式非法（E04）处理。"""
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(text, strict=False)
    except json.JSONDecodeError as exc:
        raise SandboxOutputFormatError(
            f"开发 Agent 回复不是合法 JSON：{exc.msg}", {"reply_preview": raw[:200]}
        ) from exc
    if not isinstance(parsed, dict):
        raise SandboxOutputFormatError("开发 Agent 回复的 JSON 顶层必须是对象", {})
    return parsed


@dataclass(frozen=True)
class FileChange:
    """一条文件变更（整文件或补丁片段）。"""

    path: str
    content: str
    rationale: str = ""


@dataclass(frozen=True)
class ImplementationAssessment:
    """讨论阶段的实现评估结果（供评审与其他角色质疑）。"""

    task_id: str
    role: str
    difficulty: str
    effort_hours: float
    risk_level: str
    risks: tuple[str, ...]
    dependencies: tuple[str, ...]
    expected_files: tuple[str, ...]
    open_questions: tuple[str, ...]
    approach: str
    mode: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "role": self.role,
            "difficulty": self.difficulty,
            "effort_hours": self.effort_hours,
            "risk_level": self.risk_level,
            "risks": list(self.risks),
            "dependencies": list(self.dependencies),
            "expected_files": list(self.expected_files),
            "open_questions": list(self.open_questions),
            "approach": self.approach,
            "mode": self.mode,
        }


@dataclass(frozen=True)
class Implementation:
    """执行阶段的产物：文件变更 + 可读说明 + 实际问题描述（用于回溯）。"""

    task_id: str
    files: tuple[FileChange, ...] = ()
    patch: str = ""
    notes: str = ""
    mode: str = "mock"
    attempt_no: int = 1
    usage: dict[str, int] = field(default_factory=dict)

    @property
    def paths(self) -> tuple[str, ...]:
        if self.patch:
            return ()
        return tuple(item.path for item in self.files)


class DevAgent:
    """开发 Agent：讨论评估与执行产出共用一次配置。"""

    def __init__(
        self,
        client: AIClient | None = None,
        *,
        mock_defects: Mapping[Any, str] | None = None,
    ) -> None:
        self.client = client or AIClient()
        # 键可以是 (task_id, attempt_no)，也可以只写 attempt_no（对所有任务生效）
        self.mock_defects = dict(mock_defects or {})

    def defect_for(self, task_id: str, attempt_no: int) -> str | None:
        return self.mock_defects.get(
            (task_id, attempt_no), self.mock_defects.get(attempt_no)
        )

    @property
    def mode(self) -> str:
        return self.client.mode

    def describe(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "mock_defects": sorted(str(key) for key in self.mock_defects),
        }

    # ---- 讨论阶段 ----

    def assess(
        self,
        task: Any,
        *,
        spec_summary: str = "",
        design_summary: str = "",
        peers: Sequence[str] = (),
    ) -> ImplementationAssessment:
        """评估实现难点与依赖；真实模式要求模型返回结构化 JSON。"""
        prompt = _assess_prompt(task, spec_summary, design_summary, peers)
        started = time.monotonic()
        if self.mode == "mock":
            payload = _mock_assessment(task)
            content = json.dumps(payload, ensure_ascii=False, sort_keys=True)
            self.client.record_offline_call(
                "developer", prompt, content, int((time.monotonic() - started) * 1000)
            )
        else:
            _, payload = self.client.call_json("developer", prompt)
        return _assessment_from_payload(task, payload, self.mode)

    # ---- 执行阶段 ----

    def implement(
        self,
        task: Any,
        workspace: RunWorkspace,
        *,
        attempt_no: int,
        spec_summary: str = "",
        design_summary: str = "",
        feedback: str = "",
        test_ids: Sequence[str] = (),
        workspace_context: Sequence[str] = (),
        dependency_context: str = "",
    ) -> Implementation:
        """读取规格与设计产出代码或补丁，并把文件写进隔离工作区。"""
        prompt = _implement_prompt(
            task,
            spec_summary,
            design_summary,
            feedback,
            test_ids,
            attempt_no,
            workspace_context,
            dependency_context,
        )
        started = time.monotonic()
        if self.mode == "mock":
            defect = self.defect_for(task.task_id, attempt_no)
            files = _mock_files(task, test_ids, defect)
            content = json.dumps(
                {"files": [{"path": item.path, "content": item.content} for item in files]},
                ensure_ascii=False,
            )
            self.client.record_offline_call(
                "developer",
                prompt,
                content,
                int((time.monotonic() - started) * 1000),
            )
            implementation = Implementation(
                task_id=task.task_id,
                files=tuple(files),
                notes=_mock_notes(task, defect),
                mode="mock",
                attempt_no=attempt_no,
            )
        else:
            response, payload = self.client.call_json("developer", prompt)
            implementation = _implementation_from_payload(
                task, payload, attempt_no, response.mode, str(response.call_id)
            )
            if response.usage:
                implementation = replace(implementation, usage=dict(response.usage))
            # 真实模式同样支持演示用失败注入：让"首次失败 → 退回 → 重试"
            # 在真实模型产物上也能稳定复现，而不是靠碰运气等模型写错。
            defect = self.defect_for(task.task_id, attempt_no)
            if defect:
                implementation = _inject_defect(implementation, defect)

        self._materialize(workspace, implementation)
        return implementation

    @staticmethod
    def _materialize(workspace: RunWorkspace, implementation: Implementation) -> None:
        workspace.ensure()
        if implementation.patch:
            workspace.apply_patch(implementation.patch)
            workspace.write_text(
                "dev-agent-notes.md", implementation.notes or "（无说明）"
            )
            return
        if not implementation.files:
            raise SandboxOutputFormatError(
                "开发 Agent 未产出任何文件", {"task_id": implementation.task_id}
            )
        for change in implementation.files:
            _validate_path(change.path)
            workspace.write_text(change.path, change.content)
        workspace.write_text("dev-agent-notes.md", implementation.notes or "（无说明）")


def _validate_path(path: str) -> None:
    normalized = (path or "").replace("\\", "/").strip()
    if not normalized:
        raise SandboxOutputFormatError("产物文件路径为空", {})
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise SandboxOutputFormatError("产物路径必须相对工作区根目录", {"path": path})
    if ".." in normalized.split("/"):
        raise SandboxOutputFormatError("产物路径不允许跳出工作区", {"path": path})
    suffix = "." + normalized.rsplit(".", 1)[-1].lower() if "." in normalized else ""
    if suffix not in ALLOWED_SUFFIXES:
        raise SandboxOutputFormatError(
            "产物文件类型不在允许范围内", {"path": path, "suffix": suffix}
        )


def _inject_defect(implementation: Implementation, defect: str) -> Implementation:
    """在真实模型产物上注入可控缺陷（仅演示"首次失败可追溯"用）。"""
    if implementation.patch:
        return replace(
            implementation,
            notes=implementation.notes
            + f"\n\n（演示用故障注入 `{defect}` 未应用：本次产物是补丁格式。）",
        )
    files = list(implementation.files)
    if defect == "syntax":
        for index, change in enumerate(files):
            if change.path.endswith(".py"):
                files[index] = replace(
                    change,
                    content=change.content + "\n\ndef broken(:\n    return 1\n",
                    rationale=(change.rationale + "；注入演示缺陷 syntax").strip("；"),
                )
                break
    elif defect == "test_failure":
        for index, change in enumerate(files):
            path = change.path.replace("\\", "/")
            if path.startswith("tests/") or "/test_" in path or path.startswith("test_"):
                files[index] = replace(
                    change,
                    content=change.content
                    + "\n\ndef test_declared_acceptance() -> None:\n"
                    '    assert False, "首次尝试故意失败，用于演示重试与证据追溯"\n',
                    rationale=(change.rationale + "；注入演示缺陷 test_failure").strip("；"),
                )
                break
    return replace(
        implementation,
        files=tuple(files),
        notes=implementation.notes
        + f"\n\n（演示用故障注入：`{defect}`，用于验证退回重试链路可追溯。）",
    )


# ---- 提示词 ----


def _assess_prompt(
    task: Any, spec_summary: str, design_summary: str, peers: Sequence[str]
) -> str:
    return (
        f"任务编号：{task.task_id}\n任务标题：{task.title}\n执行角色：{task.role}\n"
        f"交付物要求：{getattr(task, 'deliverable', '') or '（未指定）'}\n"
        f"依赖任务：{', '.join(task.dependencies) or '（无）'}\n"
        f"规格摘要：\n{_clip(spec_summary, 3000) or '（无）'}\n"
        f"设计摘要：\n{_clip(design_summary, 3000) or '（无）'}\n"
        f"同期角色意见：{', '.join(peers) or '（无）'}\n\n"
        "请评估本任务的实现难点与依赖，只输出 JSON："
        '{"difficulty":"low|medium|high","effort_hours":number,"risk_level":"low|medium|high",'
        '"risks":[],"dependencies":[],"expected_files":[],"open_questions":[],"approach":""}'
    )


def _implement_prompt(
    task: Any,
    spec_summary: str,
    design_summary: str,
    feedback: str,
    test_ids: Sequence[str],
    attempt_no: int,
    workspace_context: Sequence[str] = (),
    dependency_context: str = "",
) -> str:
    role = role_profile(task.role)
    existing = ", ".join(workspace_context) or "（空）"
    upstream = (
        f"\n上游模块源码（已就位，必须按这里的真实签名与返回结构调用，"
        f"不要凭猜测假设接口）：\n{dependency_context}\n"
        if dependency_context
        else ""
    )
    return (
        f"你是{role.label}角色的开发 Agent，第 {attempt_no} 次尝试。\n"
        f"任务编号：{task.task_id}\n任务标题：{task.title}\n"
        f"交付物要求：{getattr(task, 'deliverable', '') or '（未指定）'}\n"
        f"依赖任务：{', '.join(task.dependencies) or '（无）'}\n"
        f"需覆盖的测试编号：{', '.join(test_ids) or '（无）'}\n"
        f"工作区已有文件（上游任务产物，已就位，可直接 import，不要重复实现）：{existing}\n"
        f"返工意见：{_clip(feedback, 1000) or '（无，首次执行）'}\n"
        f"规格：\n{_clip(spec_summary, 4000) or '（无）'}\n"
        f"设计：\n{_clip(design_summary, 4000) or '（无）'}\n"
        f"{upstream}\n"
        "产出可执行代码或补丁，只输出 JSON，二选一："
        '{"files":[{"path":"app/x.py","content":"..."}],"notes":""} '
        '或 {"patch":"--- a/app/x.py\\n+++ b/app/x.py\\n@@ -1,1 +1,1 @@\\n-旧\\n+新","notes":""}。'
        "路径必须相对工作区根目录；只写本任务负责的文件；"
        "每次最多输出 3 个文件，每个文件保持最小可运行实现，避免超长输出导致 JSON 截断；"
        "引用的模块必须在工作区已有文件或本次产出之内；"
        "只能使用上游模块清单里真实存在的名称，禁止臆造函数名或类名；"
        "测试文件用 TEST_IDS 声明覆盖的测试编号。"
    )


# ---- mock 生成（确定性）----


def _mock_assessment(task: Any) -> dict[str, Any]:
    deliverable = getattr(task, "deliverable", "") or ""
    deps = tuple(task.dependencies)
    risky = [word for word in HIGH_RISK_WORDS if word in f"{task.title}{deliverable}"]
    if risky or len(deps) >= 2:
        difficulty, effort, risk = "high", 6.0, "high"
    elif deps or "接口" in deliverable or "实现" in deliverable:
        difficulty, effort, risk = "medium", 3.0, "medium"
    else:
        difficulty, effort, risk = "low", 1.5, "low"
    slug = _slug(task.task_id)
    expected = (
        [f"tests/test_{slug}.py"]
        if (task.role or "").lower() in TEST_ROLES
        else [f"app/{slug}.py", f"tests/test_{slug}.py"]
    )
    risks = [f"依赖 {len(deps)} 个前置任务，接口变更会连带返工"] if deps else []
    risks += [f"涉及{word}相关约束，需要额外评审" for word in risky]
    questions = []
    if not deliverable:
        questions.append("交付物未定义，需要 PM 与架构确认范围")
    if difficulty == "high" and not deps:
        questions.append("难度评估偏高但无前置任务，确认是否缺少设计输入")
    return {
        "difficulty": difficulty,
        "effort_hours": effort + 0.5 * len(deps),
        "risk_level": risk,
        "risks": risks,
        "dependencies": list(deps),
        "expected_files": expected,
        "open_questions": questions,
        "approach": (
            f"按 {task.role} 角色拆分：先落地接口与最小实现，再补测试用例 "
            f"{task.task_id}，最后交给验证执行器跑编译与测试。"
        ),
    }


def _assessment_from_payload(
    task: Any, payload: Mapping[str, Any], mode: str
) -> ImplementationAssessment:
    difficulty = str(payload.get("difficulty") or "medium").lower()
    if difficulty not in {"low", "medium", "high"}:
        difficulty = "medium"
    risk = str(payload.get("risk_level") or "medium").lower()
    if risk not in {"low", "medium", "high"}:
        risk = "medium"
    try:
        effort = float(payload.get("effort_hours") or 0)
    except (TypeError, ValueError):
        effort = 0.0
    return ImplementationAssessment(
        task_id=task.task_id,
        role=task.role,
        difficulty=difficulty,
        effort_hours=effort,
        risk_level=risk,
        risks=tuple(str(item) for item in payload.get("risks") or ()),
        dependencies=tuple(str(item) for item in payload.get("dependencies") or task.dependencies),
        expected_files=tuple(str(item) for item in payload.get("expected_files") or ()),
        open_questions=tuple(str(item) for item in payload.get("open_questions") or ()),
        approach=str(payload.get("approach") or ""),
        mode=mode,
    )


def _mock_files(
    task: Any, test_ids: Sequence[str], defect: str | None
) -> list[FileChange]:
    slug = _slug(task.task_id)
    role = (task.role or "").lower()
    module = f"app/{slug}.py"
    test_file = f"tests/test_{slug}.py"
    ids = tuple(test_ids) or (f"TEST-{task.task_id}",)
    body = (
        f'"""任务 {task.task_id}（{task.title}）的最小可运行实现。\n\n'
        f"执行角色：{task.role}；交付物要求：{getattr(task, 'deliverable', '') or '未指定'}。\n"
        '"""\n\n\n'
        f"def run(task_id: str = {task.task_id!r}) -> dict[str, str]:\n"
        '    """返回本任务的处理结果，供下游任务引用。"""\n'
        '    return {"task_id": task_id, "status": "ok"}\n'
    )
    if defect == "syntax":
        # 演示用失败注入：故意破坏语法，让编译检查真实失败（首次尝试）
        body += "\ndef broken(:\n    return 1\n"
    tests = (
        f'"""任务 {task.task_id} 的验收测试（由开发 Agent 产出）。"""\n\n'
        f"TEST_IDS = {list(ids)!r}\n\n\n"
        f"from app.{slug} import run\n\n\n"
        "def test_run_returns_ok() -> None:\n"
        f'    assert run({task.task_id!r})["status"] == "ok"\n\n\n'
        "def test_run_keeps_task_id() -> None:\n"
        f'    assert run({task.task_id!r})["task_id"] == {task.task_id!r}\n'
    )
    if defect == "test_failure":
        tests += (
            "\n\ndef test_declared_acceptance() -> None:\n"
            '    assert False, "首次尝试故意失败，用于演示重试与证据追溯"\n'
        )
    if role in TEST_ROLES:
        standalone = (
            f'"""任务 {task.task_id} 的验收测试（测试角色产出，不依赖实现文件）。"""\n\n'
            f"TEST_IDS = {list(ids)!r}\n\n\n"
            "def test_contract_is_declared() -> None:\n"
            f"    assert {list(ids)!r}\n"
        )
        if defect == "test_failure":
            standalone += (
                "\n\ndef test_declared_acceptance() -> None:\n"
                '    assert False, "首次尝试故意失败，用于演示重试与证据追溯"\n'
            )
        return [FileChange(test_file, standalone, "按测试角色产出用例")]
    if role in DOC_ROLES:
        doc = (
            f"# {task.title}\n\n- 任务编号：{task.task_id}\n- 角色：{task.role}\n"
            f"- 交付物：{getattr(task, 'deliverable', '') or '未指定'}\n\n"
            "本文件由开发 Agent 按规格与设计产出。\n"
        )
        return [FileChange(f"docs/{slug}.md", doc, "文档类交付物")]
    return [
        FileChange("app/__init__.py", '"""本次运行的产物包。"""\n', "包初始化"),
        FileChange(module, body, "实现任务交付物"),
        FileChange(test_file, tests, "覆盖声明的测试编号"),
    ]


def _mock_notes(task: Any, defect: str | None) -> str:
    lines = [f"# {task.task_id} 实现说明", ""]
    lines.append("由开发 Agent 在无密钥环境下按规格与设计确定性生成。")
    if defect:
        lines.append(f"\n本次尝试注入了演示缺陷：`{defect}`（用于验证首次失败可追溯）。")
    return "\n".join(lines) + "\n"


def _implementation_from_payload(
    task: Any, payload: Mapping[str, Any], attempt_no: int, mode: str, call_id: str
) -> Implementation:
    notes = str(payload.get("notes") or "")
    patch = str(payload.get("patch") or "")
    files: list[FileChange] = []
    raw_files = payload.get("files")
    if isinstance(raw_files, list):
        for item in raw_files:
            if not isinstance(item, Mapping):
                continue
            path = str(item.get("path") or "")
            content = item.get("content")
            if not path or not isinstance(content, str):
                raise SandboxOutputFormatError(
                    "files 元素必须包含 path 与 content", {"item": str(item)[:120]}
                )
            files.append(FileChange(path=path, content=content, rationale=str(item.get("rationale") or "")))
    if not files and not patch:
        raise SandboxOutputFormatError(
            "开发 Agent 回复既没有 files 也没有 patch",
            {"task_id": task.task_id, "call_id": call_id},
        )
    return Implementation(
        task_id=task.task_id,
        files=tuple(files),
        patch=patch,
        notes=notes or f"由 {mode} 模型生成（调用 {call_id}）。",
        mode=mode,
        attempt_no=attempt_no,
    )
