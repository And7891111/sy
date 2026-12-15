"""Built-in functional acceptance suite for the campus registration demo."""
from time import perf_counter


SUITE_ID = "campus-registration"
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
