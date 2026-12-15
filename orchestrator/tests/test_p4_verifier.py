"""P4 验证执行器测试：日志、退出结果、机器可读报告与命令白名单。"""

from __future__ import annotations

import json
import sys

import pytest

from orchestrator.sandbox.verifier import (
    FAILED,
    PASSED,
    SKIPPED,
    VerificationError,
    Verifier,
)
from orchestrator.sandbox.workspace import RunWorkspace


def _workspace(tmp_path) -> RunWorkspace:
    return RunWorkspace("R-V", "T-01", 1, tmp_path).ensure()


def _write_passing_project(workspace: RunWorkspace) -> None:
    workspace.write_text("app/__init__.py", "")
    workspace.write_text("app/calc.py", "def add(a, b):\n    return a + b\n")
    workspace.write_text(
        "tests/test_calc.py",
        'TEST_IDS = ["TEST-T-01"]\n\nfrom app.calc import add\n\n\n'
        "def test_add():\n    assert add(1, 2) == 3\n",
    )


def test_passing_project_reports_machine_readable_evidence(tmp_path):
    workspace = _workspace(tmp_path)
    _write_passing_project(workspace)

    report = Verifier(workspace, python_executable=sys.executable).verify()

    assert report.status == PASSED
    assert report.test_results(["TEST-T-01"]) == {"TEST-T-01": True}
    assert report.counts()["passed"] >= 1

    payload = json.loads(workspace.read_text("verification.json", base="reports"))
    assert payload["schema"] == "p4.verification/1.0"
    assert payload["attempt_no"] == 1
    assert payload["tests"]["declared_ids"]["TEST-T-01"] == "tests/test_calc.py"
    assert payload["artifacts"]["junit"].endswith("junit.xml")
    assert all(check["log_ref"] for check in payload["checks"] if check["status"] != SKIPPED)
    assert workspace.exists("verification.md", base="reports")


def test_failing_test_marks_report_failed(tmp_path):
    workspace = _workspace(tmp_path)
    workspace.write_text("tests/test_bad.py", 'TEST_IDS = ["TEST-T-09"]\n\n\ndef test_bad():\n    assert False\n')

    report = Verifier(workspace, python_executable=sys.executable).verify()

    assert report.status == FAILED
    assert report.test_results(["TEST-T-09"]) == {"TEST-T-09": False}
    # 未声明的编号如实记为未验证，不臆造通过
    assert report.test_results(["TEST-UNKNOWN"]) == {"TEST-UNKNOWN": False}


def test_syntax_error_fails_compile_check(tmp_path):
    workspace = _workspace(tmp_path)
    workspace.write_text("app/broken.py", "def run(:\n    return 1\n")

    report = Verifier(workspace, python_executable=sys.executable).verify()

    assert report.status == FAILED
    compile_check = next(item for item in report.checks if item.check_id == "compile")
    assert compile_check.status == FAILED
    assert compile_check.log_ref.endswith("compile.log")


def test_documents_only_project_is_skipped_not_faked(tmp_path):
    workspace = _workspace(tmp_path)
    workspace.write_text("docs/design.md", "# 设计\n")

    report = Verifier(workspace, python_executable=sys.executable).verify()

    assert report.status == SKIPPED
    assert {check.status for check in report.checks} == {SKIPPED}
    assert report.test_results(["TEST-T-01"]) == {"TEST-T-01": False}


def test_non_whitelisted_command_is_refused(tmp_path):
    workspace = _workspace(tmp_path)
    verifier = Verifier(workspace, python_executable=sys.executable)

    with pytest.raises(VerificationError):
        verifier.run(["cmd.exe", "/c", "dir"], check_id="shell")

    with pytest.raises(VerificationError):
        verifier.run([sys.executable, "-m", "pip", "install", "x"], check_id="pip")


def test_command_timeout_is_recorded_as_failure(tmp_path):
    workspace = _workspace(tmp_path)
    workspace.write_text("app/calc.py", "VALUE = 1\n")
    verifier = Verifier(workspace, python_executable=sys.executable, timeout_s=5)

    result = verifier.run(
        [sys.executable, "-c", "import time; time.sleep(3)"],
        check_id="slow",
        timeout_s=0.3,
    )

    assert result.timed_out is True
    assert result.ok is False
    assert workspace.exists("slow.log", base="logs")
