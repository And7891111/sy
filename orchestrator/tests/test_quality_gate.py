import unittest
from dataclasses import replace

from orchestrator.core.scheduler import schedule
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus
from orchestrator.quality.gate import (
    Plan, PlannedTask, assess_plan, plan_from_workflow, review_plan,
)
from orchestrator.quality.review import ArtifactEvidence, review_artifact


class QualityGateTests(unittest.TestCase):
    def setUp(self):
        self.task = TaskNode("P2-PLAN-001", "提交预约", "developer", deliverable="booking.py")
        self.meta = PlannedTask(("可创建预约",), ("REQ-01",), ("TEST-01",))
        self.plan = Plan(TaskGraph("G1", "1", (self.task,)), ("REQ-01",),
                         {self.task.task_id: self.meta})

    def test_plan_pass_has_trace_and_can_feed_p1(self):
        task = replace(self.task, status=TaskStatus.READY)
        plan = replace(self.plan, graph=replace(self.plan.graph, tasks=(task,)))
        result = review_plan(plan, lambda *_: self.fail("合格图不应退回"))
        assessment, = result.rounds
        self.assertEqual(assessment.score, 100)
        self.assertEqual(assessment.trace[0].test_ids, ("TEST-01",))
        self.assertEqual(schedule(result.approved_graph).runnable_task_ids, (task.task_id,))

    def test_graph_validation_errors_are_preserved(self):
        second = replace(self.task, task_id="P2-PLAN-002")
        scenarios = (
            ((self.task, self.task), "DUPLICATE_TASK_ID"),
            ((replace(self.task, dependencies=("missing",)),), "UNKNOWN_DEPENDENCY"),
            ((replace(self.task, dependencies=(second.task_id,)),
              replace(second, dependencies=(self.task.task_id,))), "CYCLIC_DEPENDENCY"),
            ((), "NO_TASKS"),
        )
        for nodes, code in scenarios:
            with self.subTest(code=code):
                plan = replace(self.plan, graph=replace(self.plan.graph, tasks=nodes))
                result = assess_plan(plan)
                self.assertFalse(result.passed)
                self.assertIn(code, {item.code for item in result.issues})

    def test_missing_fields_and_test_links_are_rejected(self):
        task = replace(self.task, deliverable=" ")
        plan = replace(self.plan, graph=replace(self.plan.graph, tasks=(task,)),
                       metadata={task.task_id: PlannedTask(requirement_ids=("REQ-01",))})
        result = assess_plan(plan)
        self.assertEqual(result.decision, "RETURN_TO_P2")
        self.assertEqual({item.code for item in result.issues},
                         {"MISSING_DELIVERABLE", "MISSING_CRITERIA", "REQUIREMENT_WITHOUT_TEST"})

    def test_feedback_can_regenerate_and_pass(self):
        def regenerate(draft, feedback):
            self.assertEqual(feedback.issues[0].code, "MISSING_CRITERIA")
            return replace(self.plan, graph=replace(draft.graph, version="2"))

        result = review_plan(replace(self.plan, metadata={}), regenerate)
        self.assertEqual([r.decision for r in result.rounds], ["RETURN_TO_P2", "PASS"])
        self.assertEqual(result.approved_graph.version, "2")

    def test_return_budget_cannot_be_bypassed_by_changing_requirements(self):
        plan = replace(self.plan, required_ids=("REQ-01", "REQ-02"))
        result = review_plan(plan, lambda *_: self.plan)
        self.assertIsNone(result.approved_graph)
        self.assertEqual([r.decision for r in result.rounds],
                         ["RETURN_TO_P2", "RETURN_TO_P2", "MANUAL_REVIEW"])
        self.assertEqual(result.rounds[-1].issues[-1].code, "RETURN_LIMIT")

    def test_workflow_payload_maps_original_ids(self):
        plan = plan_from_workflow({"tasks": [{
            "id": "candidate-task", "title": "预约", "role": "developer",
            "priority": "P1", "dependencies": [], "deliverable": "实现",
            "acceptance_criteria": ["可以预约"], "feature_refs": ["预约"],
        }]}, graph_id="G2", version="1", required_ids=("REQ-01",),
            feature_to_requirement={"预约": "REQ-01"},
            tests_by_task={"candidate-task": ("TEST-01",)})
        self.assertEqual(assess_plan(plan).trace[0].task_id, "candidate-task")
        self.assertTrue(assess_plan(plan).passed)

    def test_unconfirmed_requirements_and_stray_metadata_are_rejected(self):
        plan = replace(self.plan, metadata={
            self.task.task_id: replace(self.meta, requirement_ids=("REQ-99",)),
            "removed-task": self.meta,
        })
        self.assertEqual({issue.code for issue in assess_plan(plan).issues},
                         {"UNKNOWN_REQUIREMENT", "UNKNOWN_METADATA_TASK", "REQUIREMENT_WITHOUT_TEST"})

    def test_artifact_review_approves_only_with_evidence(self):
        task = replace(self.task, status=TaskStatus.REVIEW)
        result = review_artifact(task, self.meta,
                                 ArtifactEvidence(("booking.py",), {"可创建预约": True}, {"TEST-01": True}))
        self.assertEqual(result.task.status, TaskStatus.COMPLETED)
        self.assertEqual(result.assessment.score, 100)

    def test_artifact_return_and_hold(self):
        task = replace(self.task, status=TaskStatus.REVIEW)
        evidence = ArtifactEvidence(("booking.py",), {}, {"TEST-01": False})
        returned = review_artifact(task, self.meta, evidence)
        self.assertEqual(returned.task.status, TaskStatus.READY)
        self.assertEqual({i.code for i in returned.assessment.issues},
                         {"CRITERION_UNVERIFIED", "TEST_FAILED"})
        held = review_artifact(task, self.meta, evidence, previous_returns=2)
        self.assertEqual(held.task.status, TaskStatus.REVIEW)
        self.assertIsNone(held.transition)
        self.assertEqual(held.assessment.decision, "MANUAL_REVIEW")

    def test_artifact_review_enforces_p1_state_and_missing_output(self):
        evidence = ArtifactEvidence((), {"可创建预约": True}, {"TEST-01": True})
        with self.assertRaises(ValueError):
            review_artifact(self.task, self.meta, evidence)
        result = review_artifact(replace(self.task, status=TaskStatus.REVIEW), self.meta, evidence)
        self.assertEqual(result.assessment.issues[0].code, "NO_ARTIFACT")


if __name__ == "__main__":
    unittest.main()
