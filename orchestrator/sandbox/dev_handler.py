"""P4 开发 Agent 任务处理器：把工作区、开发 Agent、验证执行器和尝试台账串起来。

作业3 要求（P4 第 3、4 条）：代码与验证工具在按运行隔离的工作区执行；保存
日志、退出结果和机器可读测试报告；每次调用与重试独立编号，记录耗时、
输入输出引用与错误；向 P1 返回执行状态，向 P3 提供产物和证据。

一次 ``execute(task, attempt_no)`` 的固定流程：

1. 建本次尝试独占的工作区（``attempt-<n>/``），写入输入快照（输入引用）；
2. 台账登记尝试编号（与 P1 RunRecorder 的 attempt_no 一致）；
3. 开发 Agent 读取规格/设计/返工意见产出代码或补丁；
4. 验证执行器在工作区跑编译与测试，产出``verification.json`` 等证据；
5. 把模型调用记录并入尝试台账；
6. 返回统一结果：产物引用、日志引用、测试报告引用、
   ``criterion_results`` / ``test_results``（P3 的 ArtifactEvidence 字段）。

验证不通过**不抛异常**：执行本身成功，失败以证据形式交给 P3 判定，
由 P3 走 REQUEST_CHANGES 退回，下一轮产生新的尝试编号——这也是
"首次失败 → 重试 → 两次记录可查"的真实路径。
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Sequence

from orchestrator.core.task_graph import TaskNode
from orchestrator.sandbox.ai_client import AIClient
from orchestrator.sandbox.attempts import (
    FAILED,
    SUCCEEDED,
    VERIFICATION_FAILED,
    VERIFIED,
    AttemptLedger,
    ExecutionAttempt,
)
from orchestrator.sandbox.dev_agent import DevAgent
from orchestrator.sandbox.exceptions import SandboxError
from orchestrator.sandbox.verifier import Verifier, VerificationReport
from orchestrator.sandbox.workspace import RUNS_ROOT, RunWorkspace, SeedSource

# 结果字段口径（供 P1/P3/P5/P6 消费，字段只增不改）
RESULT_SCHEMA = "p4.execution-result/1.0"


@dataclass
class DevAgentHandler:
    """TaskHandler 实现：一次调用跑完"生成 → 验证 → 记录"。"""

    run_id: str
    client: AIClient | None = None
    dev_agent: DevAgent | None = None
    ledger: AttemptLedger | None = None
    workspace_root: str = RUNS_ROOT
    spec: Any = None
    design: Any = None
    criteria_by_task: Mapping[str, Sequence[str]] | None = None
    tests_by_task: Mapping[str, Sequence[str]] | None = None
    feedback_by_task: Mapping[str, str] | None = None
    version_store: Any = None
    verifier_timeout_s: float = 120.0
    python_executable: str | None = None
    extra_commands: Sequence[tuple[str, Sequence[str]]] = ()
    checkpoint: bool = True
    seed_dependencies: bool = True
    last_attempt: ExecutionAttempt | None = None
    last_report: VerificationReport | None = None
    last_checkpoint: Any = None

    def __post_init__(self) -> None:
        if not self.run_id:
            raise ValueError("DevAgentHandler 必须绑定 run_id")
        self.client = self.client or AIClient()
        self.dev_agent = self.dev_agent or DevAgent(self.client)
        self.ledger = self.ledger or AttemptLedger(self.run_id, self.workspace_root)
        self.criteria_by_task = dict(self.criteria_by_task or {})
        self.tests_by_task = dict(self.tests_by_task or {})
        self.feedback_by_task = dict(self.feedback_by_task or {})

    @property
    def generator_mode(self) -> str:
        """兼容既有 demo 口径：mock / real。"""
        return self.client.mode if self.client else "mock"

    @property
    def mode(self) -> str:
        return self.generator_mode

    # ---- 讨论阶段复用同一客户端 ----

    def assess(self, task: TaskNode, **kwargs: Any):
        return self.dev_agent.assess(task, **kwargs)

    # ---- 执行 ----

    def execute(self, task: TaskNode, attempt_no: int) -> dict[str, Any]:
        workspace = RunWorkspace(
            self.run_id, task.task_id, attempt_no, self.workspace_root
        ).ensure()
        sources = self._upstream_sources(task) if self.seed_dependencies else ()
        seed = workspace.seed_from(sources) if sources else None
        feedback = self._feedback_for(task, attempt_no)
        test_ids = tuple(self.tests_by_task.get(task.task_id, ()))
        criteria = tuple(self.criteria_by_task.get(task.task_id, ())) or (
            (task.deliverable,) if task.deliverable else ()
        )
        input_ref = workspace.save_inputs(
            task={
                "task_id": task.task_id,
                "title": task.title,
                "role": task.role,
                "dependencies": list(task.dependencies),
                "deliverable": task.deliverable,
                "acceptance_criteria": list(criteria),
                "test_ids": list(test_ids),
            },
            spec=self.spec,
            design=self.design,
            extra={"feedback": feedback, "attempt_no": attempt_no, "dependency_seed": seed},
        )
        attempt = self.ledger.start(
            task.task_id, attempt_no=attempt_no, input_refs=(input_ref,)
        )
        call_marker = len(self.client.calls) if self.client else 0

        try:
            implementation = self.dev_agent.implement(
                task,
                workspace,
                attempt_no=attempt_no,
                spec_summary=_summary(self.spec),
                design_summary=_summary(self.design),
                feedback=feedback,
                test_ids=test_ids,
                workspace_context=workspace.list_files(),
                dependency_context=_dependency_brief(sources),
            )
        except SandboxError as exc:
            attempt = self.ledger.add_ai_calls(attempt, self._new_calls(call_marker))
            attempt = self.ledger.finish(
                attempt,
                status=FAILED,
                error={"code": exc.code, "message": exc.message, "details": exc.details},
            )
            self.last_attempt = attempt
            raise

        attempt = self.ledger.add_ai_calls(attempt, self._new_calls(call_marker))
        # 生成完成即打检查点：验证失败后能回到"刚生成、未验证"的状态再试
        checkpoint = (
            workspace.create_checkpoint(label=f"attempt-{attempt_no} 生成完成")
            if self.checkpoint
            else None
        )
        self.last_checkpoint = checkpoint
        report = Verifier(
            workspace,
            python_executable=self.python_executable,
            timeout_s=self.verifier_timeout_s,
        ).verify(extra_commands=self.extra_commands)
        self.last_report = report

        artifact_refs = tuple(
            workspace.ref(workspace.path_of(item))
            for item in workspace.list_files()
            if "__pycache__" not in item
            and not item.endswith((".pyc", ".pyo"))
            and item != "dev-agent-notes.md"
        )
        verification_ok = report.status != "FAILED"
        criterion_results = {item: verification_ok for item in criteria}
        test_results = report.test_results(test_ids)
        duration_ms = report.duration_ms

        attempt = self.ledger.finish(
            attempt,
            status=SUCCEEDED if verification_ok else FAILED,
            output_refs=artifact_refs,
            log_refs=tuple(
                check.log_ref for check in report.checks if check.log_ref
            ),
            report_ref=report.json_ref,
            verification_status=VERIFIED if verification_ok else VERIFICATION_FAILED,
            error=(
                None
                if verification_ok
                else {
                    "code": "VERIFICATION_FAILED",
                    "message": "验证未通过，证据已提交，等待质量门禁判定",
                    "details": {
                        "report": report.json_ref,
                        "failed_checks": [
                            check.check_id
                            for check in report.checks
                            if check.status == "FAILED"
                        ],
                    },
                }
            ),
            duration_ms=duration_ms,
        )
        self.last_attempt = attempt

        if self.version_store is not None:
            self.version_store.bind_artifact(
                self.run_id,
                node_id=task.task_id,
                attempt_no=attempt_no,
                reference=artifact_refs[0] if artifact_refs else report.json_ref,
            )

        return {
            "schema": RESULT_SCHEMA,
            "task_id": task.task_id,
            "attempt_no": attempt_no,
            "status": attempt.status,
            "generator": implementation.mode,
            "workspace": report.workspace_ref,
            "artifact": artifact_refs[0] if artifact_refs else report.json_ref,
            "artifacts": list(artifact_refs),
            "logs": list(attempt.log_refs),
            "verification": {
                "status": report.status,
                "report": report.json_ref,
                "markdown": report.markdown_ref,
                "junit": report.junit_ref,
                "checks": [
                    {"check_id": check.check_id, "status": check.status}
                    for check in report.checks
                ],
                "tests": report.counts(),
            },
            "criterion_results": criterion_results,
            "test_results": test_results,
            "dependency_seed": seed,
            "evidence_refs": [report.json_ref, *artifact_refs],
            "duration_ms": attempt.duration_ms,
            "input_refs": list(attempt.input_refs),
            "checkpoint": checkpoint.as_dict() if checkpoint else None,
            "self_check": "verified" if verification_ok else "verification_failed",
        }

    def _new_calls(self, marker: int):
        if not self.client:
            return ()
        return tuple(self.client.calls[marker:])

    def _upstream_sources(self, task: TaskNode) -> tuple[SeedSource, ...]:
        """按依赖顺序找每个前置任务最近一次通过验证的尝试。"""
        sources: list[SeedSource] = []
        for dependency in task.dependencies:
            attempt = self._latest_passing(dependency)
            if attempt is None:
                continue
            workspace = RunWorkspace(
                self.run_id, dependency, attempt.attempt_no, self.workspace_root
            )
            sources.append(
                SeedSource(
                    task_id=dependency,
                    attempt_no=attempt.attempt_no,
                    workspace_dir=workspace.workspace_dir,
                    verification_status=attempt.verification_status,
                )
            )
        return tuple(sources)

    def _latest_passing(self, task_id: str) -> ExecutionAttempt | None:
        attempts = self.ledger.list_for_task(task_id)
        if not attempts:
            return None
        verified = [item for item in attempts if item.verification_status == VERIFIED]
        return verified[-1] if verified else attempts[-1]

    def _feedback_for(self, task: TaskNode, attempt_no: int) -> str:
        """返工意见 = 人工/上游给的反馈 + 上一次尝试的真实验证失败摘要。

        没有这一步，重试只是"再生成一次"，失败原因传不下去；把错误码、
        失败检查项和失败用例消息带给下一次尝试，重试才有意义。
        """
        parts: list[str] = []
        explicit = self.feedback_by_task.get(task.task_id, "")
        if explicit:
            parts.append(explicit)
        if attempt_no > 1:
            previous = self.ledger.get(task.task_id, attempt_no - 1)
            if previous is not None:
                parts.append(_failure_brief(previous))
        return "\n\n".join(parts)


def build_artifact_evidence(result: Mapping[str, Any]) -> dict[str, Any]:
    """把 P4 结果转成 P3 的 ArtifactEvidence 构造参数。"""
    return {
        "artifact_paths": tuple(result.get("artifacts") or ()),
        "criterion_results": dict(result.get("criterion_results") or {}),
        "test_results": dict(result.get("test_results") or {}),
    }


def _failure_brief(attempt: ExecutionAttempt) -> str:
    """把上一次尝试的失败证据压成给下一次尝试的返工意见。"""
    lines = [
        f"上一次尝试（#{attempt.attempt_no}）的验证结论是 {attempt.verification_status}，"
        "本次必须针对下列失败原因修正。"
    ]
    error = attempt.error or {}
    if error.get("code") or error.get("message"):
        lines.append(f"错误：{error.get('code', '')} {error.get('message', '')}".strip())
    failed = (error.get("details") or {}).get("failed_checks") or []
    if failed:
        lines.append(f"失败检查项：{', '.join(str(item) for item in failed)}")
    report = _read_json(attempt.report_ref)
    for case in (report.get("tests") or {}).get("cases") or ():
        if case.get("status") not in {"FAILED", "ERROR"}:
            continue
        message = (case.get("message") or "").strip().splitlines()
        lines.append(
            f"- 失败用例 {case.get('name')}：{message[-1][:200] if message else '无消息'}"
        )
    lines.append("请按工作区里上游模块的真实签名与返回结构调整实现。")
    return "\n".join(lines)


def _read_json(ref: str | None) -> dict[str, Any]:
    if not ref:
        return {}
    path = Path(ref)
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _public_api(text: str) -> str:
    """从上游模块源码里抽公开名称与签名，供下游只能按真实接口调用。"""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return ""
    lines: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_"):
                lines.append(f"- {_signature(node)}")
        elif isinstance(node, ast.ClassDef):
            if node.name.startswith("_"):
                continue
            bases = f"({', '.join(ast.unparse(item) for item in node.bases)})" if node.bases else ""
            lines.append(f"- class {node.name}{bases}")
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if not child.name.startswith("_"):
                        lines.append(f"  - {_signature(child)}")
        elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            # 模块级常量（如 TEST_IDS）也算公开接口
            for target in node.targets:
                if isinstance(target, ast.Name) and not target.id.startswith("_"):
                    lines.append(f"- {target.id}")
    return "\n".join(lines)


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return f"{prefix} {node.name}({ast.unparse(node.args)}){returns}"


def _dependency_brief(sources: Sequence[SeedSource], budget: int = 10000) -> str:
    """把已注入的上游模块公开接口与源码拼进提示词。

    只报文件名不够：真实模型会凭猜测假定上游返回结构（把 list 当 dict 调
    ``.get()``）甚至臆造函数名（``query_run_attempts``）。这里分两层：

    1. 先用 AST 抽出**所有**上游模块的可导入名称与签名，放在最前面且不截断，
       保证多依赖时不会因为源码太长而丢掉后面的模块；
    2. 剩余预算按模块均分给源码，让模型看到真实的返回结构。
    """
    resolved = [source for source in sources if Path(source.workspace_dir).is_dir()]
    if not resolved:
        return ""
    catalog: list[tuple[str, str]] = []  # (module, text)
    seen: set[tuple[str, int]] = set()
    api_lines: list[str] = []
    for source in resolved:
        root = Path(source.workspace_dir)
        for path in sorted(root.rglob("*.py")):
            relative = path.relative_to(root).as_posix()
            parts = relative.split("/")
            if "__pycache__" in parts or parts[0] == "tests":
                continue
            module = relative[:-3].replace("/", ".")
            try:
                text = path.read_text(encoding="utf-8")
            except OSError:
                continue
            # 后置任务的 workspace 会带上更早任务的产物，按 (模块, 内容) 去重
            key = (module, hash(text))
            if key in seen:
                continue
            seen.add(key)
            catalog.append((module, text))
            api = _public_api(text)
            if api:
                api_lines.append(f"# {source.task_id} 的 {module}（工作区路径 {relative}）\n{api}")
    if not catalog:
        return ""
    header = (
        "## 上游公开接口总表（只能使用以下名称，其他名称不存在）\n"
        + "\n".join(api_lines)
        + "\n\n## 上游模块源码（按实际签名与返回结构调用）\n"
    )
    remaining = max(budget - len(header), 1200)
    quota = max(remaining // len(catalog), 900)
    blocks: list[str] = []
    for module, text in catalog:
        block = f"# 模块 {module}\n{text}"
        if len(block) > quota:
            block = block[:quota] + "\n# …（已截断，以上为节选）"
        blocks.append(block)
    return header + "\n\n".join(blocks)


def _summary(value: Any) -> str:
    """把规格/设计对象压成提示词可用的摘要（缺省返回空串）。"""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        return "\n".join(f"{key}: {item}" for key, item in value.items())
    parts: list[str] = []
    for name in ("title", "description", "spec_id", "design_id", "version", "status"):
        if hasattr(value, name):
            parts.append(f"{name}: {getattr(value, name)}")
    modules = getattr(value, "modules", None)
    if modules:
        for module in modules:
            module_id = getattr(module, "module_id", "")
            responsibility = getattr(module, "responsibility", "")
            files = ", ".join(getattr(module, "file_scope", ()) or ())
            parts.append(f"- 模块 {module_id}：{responsibility}（文件 {files}）")
    stages = getattr(value, "stages", None)
    if stages:
        for stage in stages:
            parts.append(
                f"- 阶段 {getattr(stage, 'stage_id', '')}：{getattr(stage, 'name', '')}"
                f"（角色 {getattr(stage, 'role', '')}）"
            )
    return "\n".join(parts) if parts else str(value)
