"""Evaluate plans before scheduling and pass structured feedback to P2."""

from dataclasses import dataclass
from typing import Callable, Mapping

from orchestrator.core.task_graph import (
    TaskGraph, TaskNode, ValidationIssue, validate_task_graph,
)


PASS_SCORE = 85
MAX_RETURNS = 2


@dataclass(frozen=True)
class PlannedTask:
    criteria: tuple[str, ...] = ()
    requirement_ids: tuple[str, ...] = ()
    test_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class Plan:
    graph: TaskGraph
    required_ids: tuple[str, ...]
    metadata: Mapping[str, PlannedTask]


@dataclass(frozen=True)
class TraceRow:
    requirement_id: str
    task_id: str
    test_ids: tuple[str, ...]


@dataclass(frozen=True)
class Assessment:
    decision: str
    score: int
    scores: dict[str, int]
    issues: tuple[ValidationIssue, ...] = ()
    trace: tuple[TraceRow, ...] = ()

    @property
    def passed(self) -> bool:
        return self.decision == "PASS"


@dataclass(frozen=True)
class PlanReview:
    approved_graph: TaskGraph | None
    rounds: tuple[Assessment, ...]


def assess_plan(plan: Plan) -> Assessment:
    """Use P1's graph validator and check executable acceptance and trace links."""
    graph = plan.graph
    structural_check = validate_task_graph(graph)
    issues = list(structural_check.issues)
    if not graph.tasks:
        issues.append(ValidationIssue("NO_TASKS", "任务图至少需要一个任务"))

    deliverables = criteria = 0
    trace: list[TraceRow] = []
    required = set(plan.required_ids)
    covered: set[str] = set()
    if not required or any(not item.strip() for item in required):
        issues.append(ValidationIssue("NO_REQUIREMENT_BASELINE", "缺少有效的已确认需求编号"))

    for task_id in sorted(set(plan.metadata) - graph.by_id.keys()):
        issues.append(ValidationIssue("UNKNOWN_METADATA_TASK", "评审资料引用了图外任务", task_id))

    for task in graph.tasks:
        task_id = task.task_id
        meta = plan.metadata.get(task_id, PlannedTask())
        if task.deliverable.strip():
            deliverables += 1
        else:
            issues.append(ValidationIssue("MISSING_DELIVERABLE", "补充任务交付物", task_id))
        if meta.criteria and all(item.strip() for item in meta.criteria):
            criteria += 1
        else:
            issues.append(ValidationIssue("MISSING_CRITERIA", "补充可检查的验收条件", task_id))

        test_ids = tuple(dict.fromkeys(item for item in meta.test_ids if item.strip()))
        for req_id in dict.fromkeys(meta.requirement_ids):
            if req_id not in required or not req_id.strip():
                issues.append(ValidationIssue(
                    "UNKNOWN_REQUIREMENT", "引用了未确认的需求", task_id,
                    {"requirement_id": req_id},
                ))
                continue
            trace.append(TraceRow(req_id, task_id, test_ids))
            if test_ids:
                covered.add(req_id)

    for req_id in dict.fromkeys(plan.required_ids):
        if req_id not in covered:
            issues.append(ValidationIssue(
                "REQUIREMENT_WITHOUT_TEST", "需求缺少完整的需求、任务、测试链路",
                details={"requirement_id": req_id},
            ))

    task_count = len(graph.tasks) or 1
    scores = {
        "structure": 40 if graph.tasks and structural_check.valid else 0,
        "deliverables": 25 * deliverables // task_count,
        "acceptance_criteria": 20 * criteria // task_count,
        "traceability": 15 * len(covered) // (len(required) or 1),
    }
    score = sum(scores.values())
    decision = "PASS" if not issues and score >= PASS_SCORE else "RETURN_TO_P2"
    return Assessment(decision, score, scores, tuple(issues), tuple(trace))


def review_plan(
    draft: Plan,
    regenerate: Callable[[Plan, Assessment], Plan],
    *,
    max_returns: int = MAX_RETURNS,
) -> PlanReview:
    """Return a schedulable graph only after a pass. Reuse the confirmed baseline."""
    if max_returns < 0:
        raise ValueError("max_returns 必须大于或等于 0")
    review_history = []
    required_ids = draft.required_ids
    for round_no in range(max_returns + 1):
        assessment = assess_plan(draft)
        if assessment.passed:
            return PlanReview(draft.graph, (*review_history, assessment))
        if round_no == max_returns:
            exhausted = Assessment(
                "MANUAL_REVIEW", assessment.score, assessment.scores,
                (*assessment.issues, ValidationIssue("RETURN_LIMIT", "退回轮次已达上限")),
                assessment.trace,
            )
            return PlanReview(None, (*review_history, exhausted))
        review_history.append(assessment)
        revision = regenerate(draft, assessment)
        draft = Plan(revision.graph, required_ids, revision.metadata)


def plan_from_workflow(
    payload: Mapping,
    *,
    graph_id: str,
    version: str,
    required_ids: tuple[str, ...],
    feature_to_requirement: Mapping[str, str],
    tests_by_task: Mapping[str, tuple[str, ...]],
) -> Plan:
    """Map the older WorkflowService result to main's TaskGraph contract."""
    nodes = []
    metadata = {}
    for task in payload["tasks"]:
        task_id = task["id"]
        nodes.append(TaskNode(
            task_id, task["title"], task["role"],
            dependencies=tuple(task["dependencies"]),
            priority=int(task["priority"][1:]),
            deliverable=task["deliverable"],
        ))
        refs = task["feature_refs"]
        metadata[task_id] = PlannedTask(
            tuple(task["acceptance_criteria"]),
            tuple(feature_to_requirement.get(ref, ref) for ref in refs),
            tests_by_task.get(task_id, ()),
        )
    return Plan(TaskGraph(graph_id, version, tuple(nodes)), required_ids, metadata)
