"""Built-in functional acceptance suite for the campus registration demo."""
import subprocess
import sys
from pathlib import Path
from time import perf_counter


SUITE_ID = "campus-registration"
WORKSPACE_SUITE_ID = "workspace-compile-pytest"
FIXTURES = ("healthy", "capacity-defect")


class Registration:
    def __init__(self, capacity, enforce_capacity=True):
        self.capacity = capacity
        self.enforce_capacity = enforce_capacity
        self.students = set()

    def enroll(self, student):
        if student in self.students:
            return "duplicate"
        if self.enforce_capacity and len(self.students) >= self.capacity:
            return "full"
        self.students.add(student)
        return "accepted"


def run_campus_registration(fixture):
    if fixture not in FIXTURES:
        raise ValueError("未知的报名测试数据集")
    start = perf_counter()
    cases = []

    def check(name, student, registration, expected_result, expected_count):
        actual = {"result": registration.enroll(student), "count": len(registration.students)}
        expected = {"result": expected_result, "count": expected_count}
        cases.append({"name": name, "expected": expected, "actual": actual,
                      "passed": actual == expected})

    registration = Registration(2, enforce_capacity=fixture == "healthy")
    check("剩余名额可报名", "student-a", registration, "accepted", 1)
    check("重复报名不占名额", "student-a", registration, "duplicate", 1)
    check("最后一个名额可报名", "student-b", registration, "accepted", 2)
    check("满员后拒绝且人数保持不变", "student-c", registration, "full", 2)
    return {"suite": SUITE_ID, "fixture": fixture, "cases": cases,
            "passed": all(case["passed"] for case in cases),
            "duration_ms": round((perf_counter() - start) * 1000, 3)}


def run_workspace_checks(workspace_ref: str, *, timeout_s: float = 60.0) -> dict:
    """对开发产物工作区跑真实的 compileall + pytest，返回统一验收报告。

    没有测试文件时仍跑 compileall，保证“至少真编译过”，不写假绿灯。
    """
    start = perf_counter()
    cases = []
    if not workspace_ref:
        return {"suite": WORKSPACE_SUITE_ID, "fixture": "", "cases": cases,
                "passed": False, "duration_ms": 0.0,
                "error": "开发节点未记录 workspace，无法验收"}

    workspace = Path(workspace_ref)
    if not workspace.is_absolute():
        workspace = Path.cwd() / workspace
    workspace = workspace.resolve()
    if not workspace.is_dir():
        return {"suite": WORKSPACE_SUITE_ID, "fixture": "", "cases": cases,
                "passed": False, "duration_ms": 0.0,
                "error": f"工作区不存在：{workspace}"}

    # 1) 真编译：python -m compileall -q .
    try:
        compiled = subprocess.run(
            [sys.executable, "-m", "compileall", "-q", "."],
            cwd=str(workspace), capture_output=True, text=True,
            timeout=timeout_s,
        )
        cases.append({
            "name": "源码可编译",
            "expected": {"returncode": 0},
            "actual": {"returncode": compiled.returncode,
                       "stderr": compiled.stderr[-400:]},
            "passed": compiled.returncode == 0,
        })
    except subprocess.TimeoutExpired:
        cases.append({"name": "源码可编译", "expected": {"returncode": 0},
                      "actual": {"timeout": True}, "passed": False})

    # 2) 真测试：有测试文件才跑 pytest
    has_tests = any(
        path.name.startswith("test_") and path.suffix == ".py"
        for path in workspace.rglob("*.py")
    )
    if has_tests:
        try:
            tested = subprocess.run(
                [sys.executable, "-m", "pytest", "-q"],
                cwd=str(workspace), capture_output=True, text=True,
                timeout=timeout_s,
            )
            output = (tested.stdout + tested.stderr)[-600:]
            cases.append({
                "name": "工作区 pytest",
                "expected": {"returncode": 0},
                "actual": {"returncode": tested.returncode, "output": output},
                "passed": tested.returncode == 0,
            })
        except subprocess.TimeoutExpired:
            cases.append({"name": "工作区 pytest", "expected": {"returncode": 0},
                          "actual": {"timeout": True}, "passed": False})
    else:
        cases.append({
            "name": "工作区 pytest",
            "expected": {"has_tests": False},
            "actual": {"has_tests": False, "note": "开发产物未附带测试文件，仅完成真实编译验证"},
            "passed": True,
            "scope": "compile-only",
            "verification_level": "L1",
            "unverified_scopes": ["工作区业务测试（未附带测试文件）"],
        })

    unverified_scopes = []
    for case in cases:
        for scope in case.get("unverified_scopes") or []:
            if scope not in unverified_scopes:
                unverified_scopes.append(scope)
    return {
        "suite": WORKSPACE_SUITE_ID,
        "fixture": "",
        "cases": cases,
        "passed": all(case["passed"] for case in cases),
        "unverified_scopes": unverified_scopes,
        "duration_ms": round((perf_counter() - start) * 1000, 3),
    }
