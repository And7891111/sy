"""Review P4 evidence and apply only P1's supported task transitions."""

from dataclasses import dataclass
from typing import Mapping

from orchestrator.core.state_machine import TransitionEvent, transition_task
from orchestrator.core.task_graph import TaskNode, TaskStatus, ValidationIssue
from orchestrator.quality.gate import Assessment, MAX_RETURNS, PASS_SCORE, PlannedTask


@dataclass(frozen=True)
class ArtifactEvidence:
    artifact_paths: tuple[str, ...]
    criterion_results: Mapping[str, bool]
    test_results: Mapping[str, bool]


@dataclass(frozen=True)
class ArtifactReview:
    task: TaskNode
    assessment: Assessment
    transition: TransitionEvent | None


def review_artifact(
    task: TaskNode,
    planned: PlannedTask,
    evidence: ArtifactEvidence,
    *,
    previous_returns: int = 0,
    max_returns: int = MAX_RETURNS,
) -> ArtifactReview:
    """Approve, ask P4 for changes, or hold the task in REVIEW for a person."""
    if task.status != TaskStatus.REVIEW:
        raise ValueError("产物评审只能在 REVIEW 状态开始")
    if max_returns < 0 or not 0 <= previous_returns <= max_returns:
        raise ValueError("退回次数必须在 0 与 max_returns 之间")

    issues = []
    has_artifact = any(path.strip() for path in evidence.artifact_paths)
    if not has_artifact:
        issues.append(ValidationIssue("NO_ARTIFACT", "P4 未提交产物路径", task.task_id))
    criteria = tuple(dict.fromkeys(planned.criteria))
    tests = tuple(dict.fromkeys(item for item in planned.test_ids if item.strip()))
    if not criteria or any(not item.strip() for item in criteria):
        issues.append(ValidationIssue("MISSING_CRITERIA", "缺少有效的验收条件", task.task_id))
    for items, results, prefix in (
        (criteria, evidence.criterion_results, "CRITERION"),
        (tests, evidence.test_results, "TEST"),
    ):
        for item in items:
            if results.get(item) is True:
                continue
            code = f"{prefix}_FAILED" if item in results else f"{prefix}_UNVERIFIED"
            issues.append(ValidationIssue(code, "验收证据未通过或未提交", task.task_id, {"item": item}))

    scores = {
        "artifact": 20 if has_artifact else 0,
        "acceptance_criteria": 50 * sum(evidence.criterion_results.get(c) is True for c in criteria)
        // (len(criteria) or 1),
        "tests": 30 * sum(evidence.test_results.get(t) is True for t in tests) // len(tests)
        if tests else 30,
    }
    score = sum(scores.values())
    if not issues and score >= PASS_SCORE:
        decision = "PASS"
        transition = TransitionEvent.APPROVE
    elif previous_returns < max_returns:
        decision = "RETURN_TO_P4"
        transition = TransitionEvent.REQUEST_CHANGES
    else:
        decision = "MANUAL_REVIEW"
        transition = None
        issues.append(ValidationIssue("RETURN_LIMIT", "退回轮次已达上限", task.task_id))

    return ArtifactReview(
        transition_task(task, transition) if transition else task,
        Assessment(decision, score, scores, tuple(issues)),
        transition,
    )
