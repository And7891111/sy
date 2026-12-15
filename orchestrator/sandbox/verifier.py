"""P4 验证执行器：在隔离工作区里跑代码与验证工具，产出机器可读报告。

作业3 要求（P4 第 3、4 条）：保存日志、退出结果和机器可读测试报告；
向 P3 提供产物和证据。

执行约束：
- 只允许在本次尝试的 ``workspace/`` 里跑（``cwd`` 固定，不允许外部路径）；
- 只允许白名单程序（默认 ``python -m compileall`` / ``python -m pytest``），
  不经 shell，避免命令拼接注入；
- 子进程环境剔除了 ``LLM_API_KEY`` 等凭据，产物代码拿不到后端密钥；
- 每个命令独立超时，超时按失败处理并保留已有输出。

产物：
- ``logs/<check>.log``：命令完整标准输出与错误输出（退出结果可回溯）；
- ``reports/junit.xml``：pytest 原生机器可读结果；
- ``reports/verification.json``：本模块统一 schema 的机器可读报告；
- ``reports/verification.md``：同一份报告的人读版本。
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

from orchestrator.sandbox.exceptions import SandboxError
from orchestrator.sandbox.workspace import RunWorkspace

REPORT_SCHEMA = "p4.verification/1.0"
PASSED = "PASSED"
FAILED = "FAILED"
SKIPPED = "SKIPPED"
ERROR = "ERROR"

# 允许的可执行程序与模块白名单
ALLOWED_MODULES: tuple[str, ...] = ("compileall", "pytest", "unittest")
DEFAULT_TIMEOUT_S = 120.0

# 不进子进程环境的凭据类变量
_SECRET_SUFFIXES = ("_KEY", "_TOKEN", "_SECRET", "_PASSWORD")
_DROP_ENV = {"PYTHONPATH", "PYTHONSTARTUP"}

_TEST_FILE = re.compile(r"(^|/)(test_[^/]*\.py|[^/]*_test\.py)$")


class VerificationError(SandboxError):
    """验证无法执行（不是验证不通过）：命令越权、工作区缺失等。"""

    code = "VERIFICATION_UNAVAILABLE"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _child_env() -> dict[str, str]:
    """剔除凭据与仓库路径，产物代码不能读到后端密钥。"""
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper in _DROP_ENV or upper.endswith(_SECRET_SUFFIXES) or upper.startswith("LLM_"):
            continue
        env[key] = value
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


@dataclass(frozen=True)
class CommandResult:
    """一条验证命令的退出结果。"""

    check_id: str
    argv: tuple[str, ...]
    exit_code: int
    duration_ms: int
    timed_out: bool
    log_ref: str
    output_tail: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def as_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "argv": list(self.argv),
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
            "timed_out": self.timed_out,
            "log_ref": self.log_ref,
        }


@dataclass(frozen=True)
class CheckResult:
    """一项检查的结论（编译 / 测试 / 自定义命令）。"""

    check_id: str
    name: str
    kind: str
    status: str
    exit_code: int
    duration_ms: int
    log_ref: str
    summary: str
    details: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "check_id": self.check_id,
            "name": self.name,
            "kind": self.kind,
            "status": self.status,
            "exit_code": self.exit_code,
            "duration_ms": self.duration_ms,
            "log_ref": self.log_ref,
            "summary": self.summary,
            "details": dict(self.details),
        }


@dataclass(frozen=True)
class TestCaseResult:
    """单个测试用例的结果（来自 junit XML）。"""

    test_id: str
    name: str
    status: str
    duration_ms: int
    message: str
    file: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "test_id": self.test_id,
            "name": self.name,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "message": self.message,
            "file": self.file,
        }


@dataclass(frozen=True)
class VerificationReport:
    """一次尝试的验证报告（机器可读 + 人读）。"""

    report_id: str
    run_id: str
    task_id: str
    attempt_no: int
    status: str
    started_at: str
    finished_at: str
    duration_ms: int
    checks: tuple[CheckResult, ...]
    tests: tuple[TestCaseResult, ...]
    declared_test_ids: dict[str, str]
    json_ref: str
    markdown_ref: str
    junit_ref: str | None
    workspace_ref: str

    @property
    def failed(self) -> bool:
        return self.status == FAILED

    def counts(self) -> dict[str, int]:
        return {
            "total": len(self.tests),
            "passed": sum(1 for item in self.tests if item.status == PASSED),
            "failed": sum(1 for item in self.tests if item.status in {FAILED, ERROR}),
            "skipped": sum(1 for item in self.tests if item.status == SKIPPED),
        }

    def test_results(self, planned_ids: Iterable[str] = ()) -> dict[str, bool]:
        """把 P2/P3 声明的测试编号映射成通过与否，供 ArtifactEvidence 使用。

        映射规则：测试文件里用 ``TEST_IDS = [...]`` 声明覆盖的编号；该文件的
        全部用例通过才算 True。未声明的编号如实记为 False（未验证）。
        """
        planned = [item for item in planned_ids if item and item.strip()]
        if not planned:
            return {}
        results: dict[str, bool] = {}
        for planned_id in planned:
            relative = self.declared_test_ids.get(planned_id)
            if relative is None:
                results[planned_id] = False
                continue
            cases = [
                case for case in self.tests if case.file.endswith(relative)
            ] or list(self.tests)
            results[planned_id] = bool(cases) and all(
                case.status == PASSED for case in cases
            )
        return results

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": REPORT_SCHEMA,
            "report_id": self.report_id,
            "run_id": self.run_id,
            "task_id": self.task_id,
            "attempt_no": self.attempt_no,
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "checks": [check.as_dict() for check in self.checks],
            "tests": {
                **self.counts(),
                "declared_ids": dict(self.declared_test_ids),
                "cases": [case.as_dict() for case in self.tests],
            },
            "artifacts": {
                "json": self.json_ref,
                "markdown": self.markdown_ref,
                "junit": self.junit_ref,
                "workspace": self.workspace_ref,
            },
        }


class Verifier:
    """在隔离工作区内执行验证工具并产出报告。"""

    def __init__(
        self,
        workspace: RunWorkspace,
        *,
        python_executable: str | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self.workspace = workspace
        self.python_executable = python_executable or sys.executable
        self.timeout_s = timeout_s

    # ---- 命令执行 ----

    def run(
        self,
        argv: Sequence[str],
        *,
        check_id: str,
        timeout_s: float | None = None,
    ) -> CommandResult:
        self._assert_allowed(argv)
        self.workspace.ensure()
        started = time.monotonic()
        timed_out = False
        exit_code = -1
        output = ""
        try:
            completed = subprocess.run(  # noqa: S603 - 白名单 + 无 shell
                list(argv),
                cwd=str(self.workspace.workspace_dir),
                env=_child_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_s or self.timeout_s,
                shell=False,
                check=False,
            )
            exit_code = completed.returncode
            output = (completed.stdout or "") + (completed.stderr or "")
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            exit_code = -9
            output = _decode(exc.stdout) + _decode(exc.stderr)
            output += f"\n[verifier] 命令超时（{timeout_s or self.timeout_s} 秒）已终止\n"
        except OSError as exc:
            raise VerificationError(
                f"验证命令无法启动：{exc}", {"argv": list(argv)}
            ) from exc

        duration_ms = int((time.monotonic() - started) * 1000)
        log_path = self.workspace.write_text(
            f"{check_id}.log",
            f"$ {' '.join(argv)}\nexit_code={exit_code} timed_out={timed_out} "
            f"duration_ms={duration_ms}\n\n{output}",
            base="logs",
        )
        return CommandResult(
            check_id=check_id,
            argv=tuple(argv),
            exit_code=exit_code,
            duration_ms=duration_ms,
            timed_out=timed_out,
            log_ref=self.workspace.ref(log_path),
            output_tail=output[-2000:],
        )

    def _assert_allowed(self, argv: Sequence[str]) -> None:
        if not argv:
            raise VerificationError("验证命令不能为空", {})
        program = os.path.basename(str(argv[0])).lower()
        python_ok = program in {
            os.path.basename(self.python_executable).lower(),
            "python",
            "python3",
            "py",
        }
        if not python_ok:
            raise VerificationError(
                "验证执行器只允许启动 Python 解释器", {"program": program}
            )
        if len(argv) >= 3 and argv[1] == "-m":
            module = str(argv[2])
            if module not in ALLOWED_MODULES:
                raise VerificationError(
                    "验证模块不在白名单内",
                    {"module": module, "allowed": list(ALLOWED_MODULES)},
                )

    # ---- 验证计划 ----

    def verify(self, *, extra_commands: Iterable[tuple[str, Sequence[str]]] = ()) -> VerificationReport:
        self.workspace.ensure()
        started_at = _now()
        started = time.monotonic()
        checks: list[CheckResult] = []
        tests: tuple[TestCaseResult, ...] = ()
        junit_ref: str | None = None

        python_files = self.workspace.list_files(suffixes=(".py",))
        if python_files:
            result = self.run(
                [self.python_executable, "-m", "compileall", "-q", "."],
                check_id="compile",
            )
            checks.append(
                CheckResult(
                    check_id="compile",
                    name="Python 语法编译",
                    kind="compile",
                    status=PASSED if result.ok else FAILED,
                    exit_code=result.exit_code,
                    duration_ms=result.duration_ms,
                    log_ref=result.log_ref,
                    summary=(
                        f"{len(python_files)} 个 Python 文件通过编译"
                        if result.ok
                        else "存在语法错误，编译失败"
                    ),
                    details={"files": list(python_files)},
                )
            )
        else:
            checks.append(
                CheckResult(
                    check_id="compile",
                    name="Python 语法编译",
                    kind="compile",
                    status=SKIPPED,
                    exit_code=0,
                    duration_ms=0,
                    log_ref="",
                    summary="本次产物不含 Python 文件，跳过编译检查",
                    details={},
                )
            )

        test_files = self.workspace.list_files(suffixes=(".py",))
        pytest_targets = tuple(item for item in test_files if _TEST_FILE.search(item))
        if pytest_targets:
            junit_path = self.workspace.reports_dir / "junit.xml"
            if junit_path.exists():
                junit_path.unlink()
            result = self.run(
                [
                    self.python_executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    "--junit-xml",
                    str(junit_path),
                ],
                check_id="pytest",
                timeout_s=max(self.timeout_s, 180.0),
            )
            tests, declared = _parse_junit(junit_path) if junit_path.exists() else ((), {})
            junit_ref = self.workspace.ref(junit_path) if junit_path.exists() else None
            missing_pytest = "No module named pytest" in result.output_tail
            if missing_pytest:
                status = SKIPPED
                summary = "当前环境未安装 pytest，已跳过测试执行（报告标注为未验证）"
            elif result.timed_out:
                status = FAILED
                summary = "测试执行超时"
            elif result.exit_code == 0:
                status = PASSED
                summary = f"{len(tests)} 个用例全部通过"
            else:
                status = FAILED
                failed = sum(1 for item in tests if item.status in {FAILED, ERROR})
                summary = f"测试未通过（退出码 {result.exit_code}，失败 {failed} 个用例）"
            checks.append(
                CheckResult(
                    check_id="pytest",
                    name="自动化测试",
                    kind="test",
                    status=status,
                    exit_code=result.exit_code,
                    duration_ms=result.duration_ms,
                    log_ref=result.log_ref,
                    summary=summary,
                    details={
                        "test_files": list(pytest_targets),
                        "junit": junit_ref,
                        "declared_ids": declared,
                    },
                )
            )
            declared_ids = declared
        else:
            checks.append(
                CheckResult(
                    check_id="pytest",
                    name="自动化测试",
                    kind="test",
                    status=SKIPPED,
                    exit_code=0,
                    duration_ms=0,
                    log_ref="",
                    summary="本次产物不含测试文件，未执行测试",
                    details={},
                )
            )
            declared_ids = {}

        for check_id, argv in extra_commands:
            result = self.run(argv, check_id=check_id)
            checks.append(
                CheckResult(
                    check_id=check_id,
                    name=check_id,
                    kind="command",
                    status=PASSED if result.ok else FAILED,
                    exit_code=result.exit_code,
                    duration_ms=result.duration_ms,
                    log_ref=result.log_ref,
                    summary=f"自定义验证命令退出码 {result.exit_code}",
                    details={"argv": list(argv)},
                )
            )

        if any(check.status == FAILED for check in checks) or any(
            case.status in {FAILED, ERROR} for case in tests
        ):
            status = FAILED
        elif all(check.status == SKIPPED for check in checks) and not tests:
            status = SKIPPED
        else:
            status = PASSED

        finished_at = _now()
        duration_ms = int((time.monotonic() - started) * 1000)
        report = VerificationReport(
            report_id=f"VR-{self.workspace.run_id}-{self.workspace.task_id}-a{self.workspace.attempt_no}",
            run_id=self.workspace.run_id,
            task_id=self.workspace.task_id,
            attempt_no=self.workspace.attempt_no,
            status=status,
            started_at=started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
            checks=tuple(checks),
            tests=tuple(tests),
            declared_test_ids=dict(declared_ids),
            json_ref=self.workspace.ref(self.workspace.reports_dir / "verification.json"),
            markdown_ref=self.workspace.ref(self.workspace.reports_dir / "verification.md"),
            junit_ref=junit_ref,
            workspace_ref=self.workspace.ref(self.workspace.workspace_dir),
        )
        self.workspace.write_json("verification.json", report.as_dict(), base="reports")
        self.workspace.write_text("verification.md", _markdown(report), base="reports")
        return report


def _decode(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _parse_junit(path: Path) -> tuple[tuple[TestCaseResult, ...], dict[str, str]]:
    """解析 junit XML，返回用例结果与测试文件声明的编号映射。"""
    if not path.is_file():
        return (), {}
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        return (), {}
    cases: list[TestCaseResult] = []
    for node in root.iter("testcase"):
        classname = node.get("classname") or ""
        name = node.get("name") or ""
        file_attr = (node.get("file") or "").replace("\\", "/")
        status = PASSED
        message = ""
        for child in node:
            tag = child.tag.lower()
            if tag in {"failure", "error"}:
                status = FAILED if tag == "failure" else ERROR
                message = (child.get("message") or "").strip()[:500]
            elif tag == "skipped":
                status = SKIPPED
                message = (child.get("message") or "skipped").strip()[:500]
        try:
            duration_ms = int(float(node.get("time") or 0) * 1000)
        except ValueError:
            duration_ms = 0
        cases.append(
            TestCaseResult(
                test_id=f"{classname}::{name}" if classname else name,
                name=name,
                status=status,
                duration_ms=duration_ms,
                message=message,
                file=file_attr,
            )
        )
    return tuple(cases), _declared_test_ids(path.parent.parent / "workspace")


def _declared_test_ids(workspace_dir: Path) -> dict[str, str]:
    """读取测试文件里的 ``TEST_IDS = [...]`` 声明，建立 编号 → 文件 映射。"""
    mapping: dict[str, str] = {}
    if not workspace_dir.is_dir():
        return mapping
    for path in sorted(workspace_dir.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in tree.body:
            if not isinstance(node, ast.Assign):
                continue
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
            if "TEST_IDS" not in names:
                continue
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, SyntaxError):
                continue
            if not isinstance(value, (list, tuple)):
                continue
            for item in value:
                mapping[str(item)] = path.relative_to(workspace_dir).as_posix()
    return mapping


def _markdown(report: VerificationReport) -> str:
    counts = report.counts()
    lines = [
        f"# 验证报告 {report.report_id}",
        "",
        f"- 运行：`{report.run_id}` · 任务：`{report.task_id}` · 尝试：#{report.attempt_no}",
        f"- 结论：**{report.status}**（{report.duration_ms} ms）",
        f"- 用例：{counts['total']} 个，通过 {counts['passed']}，失败 {counts['failed']}，跳过 {counts['skipped']}",
        f"- 工作区：`{report.workspace_ref}`",
        "",
        "## 检查项",
        "",
        "| 检查 | 类型 | 结论 | 耗时(ms) | 日志 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for check in report.checks:
        log = f"`{check.log_ref}`" if check.log_ref else "—"
        lines.append(
            f"| {check.name} | {check.kind} | {check.status} | {check.duration_ms} | {log} |"
        )
    if report.tests:
        lines += [
            "",
            "## 测试用例",
            "",
            "| 用例 | 结论 | 耗时(ms) | 文件 |",
            "| --- | --- | --- | --- |",
        ]
        for case in report.tests:
            lines.append(
                f"| {case.test_id} | {case.status} | {case.duration_ms} | `{case.file}` |"
            )
    if report.declared_test_ids:
        lines += ["", "## 声明编号映射", ""]
        for test_id, relative in report.declared_test_ids.items():
            lines.append(f"- `{test_id}` → `{relative}`")
    lines.append("")
    return "\n".join(lines)
