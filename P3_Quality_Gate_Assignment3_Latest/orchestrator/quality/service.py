"""Assignment 3 P3 facade: independent quality review, gates and replay.

Uses P1/P2/P4 contracts without replacing their state machine or gateway.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from orchestrator.core.events import EventJournal, EventType
from orchestrator.core.run_records import NodeOutcome, RunRecorder
from orchestrator.core.task_graph import TaskStatus, ValidationIssue
from orchestrator.core.versioning import RunVersionStore, content_digest
from orchestrator.decomposer.planning import PlanningResult
from orchestrator.decomposer.requirement import PrdPackage
from orchestrator.quality.gate import Assessment, Plan, PlannedTask, assess_plan
from orchestrator.quality.review import ArtifactEvidence, review_artifact


class QualityHistory:
    """Persistent, append-only quality records, including rejected attempts."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS quality_reviews (
                seq INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL, stage TEXT NOT NULL, task_id TEXT NOT NULL,
                attempt INTEGER NOT NULL, created_at TEXT NOT NULL, body TEXT NOT NULL,
                UNIQUE(run_id, stage, task_id, attempt))""")

    def append(self, run_id, stage, task_id, attempt, body):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO quality_reviews(run_id,stage,task_id,attempt,created_at,body) VALUES(?,?,?,?,?,?)",
                       (run_id, stage, task_id, attempt, datetime.now(timezone.utc).isoformat(),
                        json.dumps(body, ensure_ascii=False, sort_keys=True)))

    def list(self, run_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            rows = db.execute("SELECT seq,stage,task_id,attempt,created_at,body FROM quality_reviews WHERE run_id=? ORDER BY seq",
                              (run_id,)).fetchall()
        return [{"sequence": s, "stage": st, "task_id": t, "attempt_no": a,
                 "created_at": ts, **json.loads(b)} for s, st, t, a, ts, b in rows]


def _issue(code, message, task_id=None, **details):
    return ValidationIssue(code, message, task_id, details)


def requirement_issues(prd: PrdPackage) -> tuple[ValidationIssue, ...]:
    """Check frozen P2 baseline without rewriting its IDs or inventing criteria."""
    issues = []
    for field in ("prd_id", "version", "title"):
        if not getattr(prd, field).strip():
            issues.append(_issue("PRD_FIELD_MISSING", field))
    for field in ("target_users", "scope", "acceptance_criteria"):
        values = getattr(prd, field)
        if not values or any(not value.strip() for value in values):
            issues.append(_issue("PRD_FIELD_MISSING", field))
    if not prd.requirements:
        issues.append(_issue("NO_REQUIREMENTS", "需求基线为空"))
    reqs, acceptances = set(), set()
    for r in prd.requirements:
        rid = r.requirement_id
        if not rid.strip() or rid in reqs:
            issues.append(_issue("INVALID_REQUIREMENT_ID", rid))
        reqs.add(rid)
        if not r.title.strip() or not r.description.strip() or not r.source_refs:
            issues.append(_issue("REQUIREMENT_INCOMPLETE", rid))
        if not r.acceptance_ids:
            issues.append(_issue("NO_ACCEPTANCE_ID", rid))
        for ac in r.acceptance_ids:
            if not ac.strip() or ac in acceptances:
                issues.append(_issue("INVALID_ACCEPTANCE_ID", ac, requirement_id=rid))
            acceptances.add(ac)
    return tuple(issues)


def plan_from_p2(prd: PrdPackage, planning: PlanningResult) -> Plan:
    """Use P2's native task WBS with actual acceptance and test IDs."""
    metadata = {}
    for node in planning.wbs:
        if node.node_type == "TASK":
            if node.task_id in metadata:
                raise ValueError(f"Duplicate WBS task: {node.task_id}")
            metadata[node.task_id] = PlannedTask(
                node.acceptance_criteria, node.requirement_ids, node.test_ids)
    return Plan(planning.decomposition.graph,
                tuple(r.requirement_id for r in prd.requirements), metadata)


def assess_p2_plan(prd: PrdPackage, planning: PlanningResult,
                   *, roles: set[str] | None = None) -> Assessment:
    plan = plan_from_p2(prd, planning)
    basic = assess_plan(plan)
    issues = list(basic.issues) + list(requirement_issues(prd))
    if planning.prd_id != prd.prd_id:
        issues.append(_issue("BASELINE_MISMATCH", "PRD ID mismatch"))
    expected = {r.requirement_id: set(r.acceptance_ids) for r in prd.requirements}
    covered = set()
    for task in plan.graph.tasks:
        meta = plan.metadata.get(task.task_id, PlannedTask())
        if not meta.requirement_ids or not meta.test_ids:
            issues.append(_issue("TASK_TRACE_MISSING", "Task needs requirement and test links", task.task_id))
        if task.status not in (TaskStatus.PLANNED, TaskStatus.WAITING, TaskStatus.READY):
            issues.append(_issue("INVALID_INITIAL_STATE", task.status.value, task.task_id))
        if roles is not None and task.role not in roles:
            issues.append(_issue("UNSUPPORTED_ROLE", task.role, task.task_id))
    for row in planning.wbs:
        if row.node_type != "TASK":
            continue
        valid_ids = set().union(*(expected.get(r, set()) for r in row.requirement_ids))
        if set(row.acceptance_ids) - valid_ids:
            issues.append(_issue("UNKNOWN_ACCEPTANCE_ID", "Acceptance not in mapped requirements", row.task_id))
        if row.test_ids and row.acceptance_criteria:
            covered.update(set(row.acceptance_ids) & valid_ids)
    for ac in sorted(set().union(*expected.values()) - covered):
        issues.append(_issue("ACCEPTANCE_UNCOVERED", ac))
    for row in planning.traceability:
        if row.requirement_id not in expected or not row.task_ids or not row.test_ids:
            issues.append(_issue("TRACE_ROW_INVALID", row.requirement_id))
        elif not expected[row.requirement_id] <= set(row.acceptance_ids):
            issues.append(_issue("TRACE_ACCEPTANCE_MISSING", row.requirement_id))
        if set(row.task_ids) - plan.graph.by_id.keys():
            issues.append(_issue("TRACE_TASK_UNKNOWN", row.requirement_id))
    if set(expected) - {row.requirement_id for row in planning.traceability}:
        issues.append(_issue("TRACE_REQUIREMENT_MISSING", "Missing matrix row"))
    return replace(basic, decision="RETURN_TO_P2" if issues else basic.decision,
                   issues=tuple(issues))


class QualityService:
    """P3 orchestration boundary; caller must not schedule an unapproved graph."""

    def __init__(self, history: QualityHistory, journal: EventJournal):
        self.history, self.journal = history, journal

    def _record(self, run_id, stage, attempt, assessment, *, task_id="", extra=None):
        payload = {"assessment": asdict(assessment), **(extra or {})}
        self.history.append(run_id, stage, task_id, attempt, payload)
        identity = f"{run_id}:{stage}:{task_id}:{attempt}"
        self.journal.emit(run_id, EventType.REVIEW_STARTED, task_id=task_id or None,
                          payload={"session_id": identity, "stage": stage, "attempt_no": attempt})
        self.journal.emit(run_id, EventType.REVIEW_OPINION, task_id=task_id or None,
                          payload={"session_id": identity, "reviewer_id": "p3-quality",
                                   "opinion": payload})
        self.journal.emit(run_id, EventType.REVIEW_CONSENSUS, task_id=task_id or None,
                          payload={"session_id": identity, "consensus": asdict(assessment)},
                          operation_result=assessment.decision)

    def requirements(self, run_id, prd, *, attempt=1):
        issues = requirement_issues(prd)
        result = Assessment("RETURN_TO_P2" if issues else "PASS", 0 if issues else 100,
                            {"baseline": 0 if issues else 100}, issues)
        self._record(run_id, "REQUIREMENTS", attempt, result,
                     extra={"prd_id": prd.prd_id, "prd_version": prd.version,
                            "prd_digest": content_digest(prd),
                            "open_questions": list(prd.open_questions)})
        return result

    def preflight(self, run_id, prd, planning, *, attempt=1, max_returns=2, roles=None):
        if attempt < 1 or max_returns < 0:
            raise ValueError("Invalid attempt/rework budget")
        prior = [r for r in self.history.list(run_id) if r["stage"] == "PREFLIGHT"]
        if attempt != len(prior) + 1 or any(r["assessment"]["decision"] != "RETURN_TO_P2" for r in prior):
            raise ValueError("Plan review attempts must be sequential; terminal decisions cannot be overwritten")
        if prior and prior[0]["prd_digest"] != content_digest(prd):
            raise ValueError("Changing the PRD requires a new run")
        result = assess_p2_plan(prd, planning, roles=roles)
        graph = planning.decomposition.graph
        trial = None
        if result.passed:
            trial = asdict(RunVersionStore().trial_run(graph))
        elif attempt > max_returns:
            result = replace(result, decision="MANUAL_REVIEW",
                             issues=(*result.issues, _issue("RETURN_LIMIT", "Plan needs human review")))
        self._record(run_id, "PREFLIGHT", attempt, result,
                     extra={"graph_id": graph.graph_id, "graph_version": graph.version,
                            "graph_digest": content_digest(graph), "prd_digest": content_digest(prd),
                            "trial": trial,
                            "task_node_digests": {t.task_id: content_digest(replace(t, status=TaskStatus.PLANNED))
                                                  for t in graph.tasks},
                            "task_plan_digests": {tid: content_digest(meta)
                                                  for tid, meta in plan_from_p2(prd, planning).metadata.items()}})
        return graph if result.passed else None

    def artifact(self, run_id, task, planned, recorder: RunRecorder, *,
                 artifact_root: str | Path, criterion_results: Mapping[str, bool],
                 test_results: Mapping[str, bool], verifier: str, max_returns=2):
        """Consume actual P4/P1 attempt record; never infer pass from artifact existence.
        Results must come from trusted test runner / independent human, not browser input.
        """
        if max_returns < 0:
            raise ValueError("Invalid return budget")
        if not verifier.strip():
            raise ValueError("Verifier required")
        if task.status is not TaskStatus.REVIEW:
            raise ValueError("Task must be in REVIEW")
        run = recorder.get_run(run_id)
        approvals = [r for r in self.history.list(run_id)
                     if r["stage"] == "PREFLIGHT" and r["assessment"]["decision"] == "PASS"]
        if not approvals:
            raise ValueError("No P3-approved preflight for this run")
        approved = approvals[-1]
        if (run.graph_id != approved["graph_id"] or run.graph_version != approved["graph_version"]
                or approved["task_plan_digests"].get(task.task_id) != content_digest(planned)
                or approved["task_node_digests"].get(task.task_id) != content_digest(replace(task, status=TaskStatus.PLANNED))):
            raise ValueError("Run or task metadata differs from approved plan")
        attempts = [n for n in run.node_runs if n.task_id == task.task_id]
        if not attempts or attempts[-1].outcome is not NodeOutcome.SUCCEEDED:
            raise ValueError("Latest P4 attempt has no successful execution record")
        current = attempts[-1]
        prior = [r for r in self.history.list(run_id)
                 if r["stage"] == "ARTIFACT" and r["task_id"] == task.task_id]
        previous = sum(r["assessment"]["decision"] == "RETURN_TO_P4" for r in prior)
        if any(r["attempt_no"] == current.attempt_no for r in prior):
            raise ValueError("Attempt already reviewed; rerun to submit fresh evidence")
        root = Path(artifact_root).resolve()
        output = current.result or {}
        raw = output.get("artifact")
        references = {}
        if isinstance(raw, str) and raw:
            path = Path(raw).resolve()
            if path.is_relative_to(root) and path.is_file() and path.stat().st_size:
                references[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()
        # P4 mock artifacts are explicitly placeholders, never actual acceptance evidence.
        mock = output.get("generator") == "mock"
        tests = planned.test_ids
        evidence = ArtifactEvidence(tuple(references) if not mock else (),
                                    dict(criterion_results), dict(test_results))
        if not tests:
            evidence = replace(evidence, artifact_paths=())
        result = review_artifact(task, planned, evidence,
                                 previous_returns=min(previous, max_returns), max_returns=max_returns)
        self._record(run_id, "ARTIFACT", current.attempt_no, result.assessment,
                     task_id=task.task_id,
                     extra={"artifact_sha256": references, "criterion_results": dict(criterion_results),
                            "test_results": dict(test_results), "verifier": verifier,
                            "generator": output.get("generator", "unspecified"),
                            "graph_id": run.graph_id, "graph_version": run.graph_version})
        return result
