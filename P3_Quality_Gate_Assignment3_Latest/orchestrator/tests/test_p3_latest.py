import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from orchestrator.core.events import EventJournal, EventType
from orchestrator.core.run_records import RunRecorder
from orchestrator.core.execution_control import ExecutionController, ExecutionTerminal
from orchestrator.core.task_graph import TaskStatus
from orchestrator.decomposer.service import ProductWorkflowService
from orchestrator.decomposer.model_gateway import ModelGateway
from orchestrator.quality.service import QualityService, QualityHistory, plan_from_p2
from orchestrator.quality.agent import propose_acceptances
from orchestrator.sandbox.executor import SandboxExecutor
from orchestrator.sandbox.llm_handler import LLMHandler


class FileHandler:
    """Test fixture, not a claim that arbitrary generated implementations work."""
    def __init__(self, root):
        self.root = root

    def execute(self, task, attempt_no):
        p = self.root / f"{task.task_id}-{attempt_no}.txt"
        p.write_text(task.deliverable, encoding="utf-8")
        return {"artifact": str(p), "generator": "integration-fixture"}


class P3LatestTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.journal = EventJournal()
        self.history = QualityHistory(self.root / "quality.sqlite")
        self.service = QualityService(self.history, self.journal)
        product = ProductWorkflowService(gateway=ModelGateway(api_key=""))
        result = product.run_from_idea("校园图书预约系统", operator="teacher")
        self.prd = result.session.prd
        self.planning = result.planning
        self.plan = plan_from_p2(self.prd, self.planning)

    def test_native_p2_preflight_and_replay(self):
        self.assertTrue(self.service.requirements("R1", self.prd).passed)
        graph = self.service.preflight("R1", self.prd, self.planning)
        self.assertEqual(graph, self.plan.graph)
        replay = QualityHistory(self.root / "quality.sqlite").list("R1")
        self.assertTrue(replay[-1]["trial"]["valid"])
        self.assertEqual(replay[-1]["assessment"]["decision"], "PASS")
        self.assertEqual(self.journal.list_for_run("R1")[-1].event_type, EventType.REVIEW_CONSENSUS)

    def test_missing_acceptance_and_role_hold(self):
        defect = replace(self.prd, requirements=(replace(self.prd.requirements[0], acceptance_ids=()), *self.prd.requirements[1:]))
        self.assertFalse(self.service.requirements("R2", defect).passed)
        self.assertIsNone(self.service.preflight("R2", self.prd, self.planning, roles={"unsupported"}, max_returns=1))
        self.assertIsNone(self.service.preflight("R2", self.prd, self.planning, roles={"unsupported"}, max_returns=1, attempt=2))
        self.assertEqual(self.history.list("R2")[-1]["assessment"]["decision"], "MANUAL_REVIEW")

    def test_retry_and_failed_attempt_preserved(self):
        graph = self.service.preflight("R3", self.prd, self.planning)
        recorder = RunRecorder(self.journal)
        recorder.start_run("R3", graph.graph_id, graph.version)
        sandbox = SandboxExecutor(recorder, FileHandler(self.root), retry_backoff_s=0)
        task = replace(graph.tasks[0], status=TaskStatus.READY)
        meta = self.plan.metadata[task.task_id]
        sandbox.run_task("R3", task)
        review_task = replace(task, status=TaskStatus.REVIEW)
        failed = self.service.artifact("R3", review_task, meta, recorder, artifact_root=self.root,
                                       criterion_results={}, test_results={}, verifier="fixture")
        self.assertEqual(failed.assessment.decision, "RETURN_TO_P4")
        sandbox.run_task("R3", failed.task)
        current = recorder.get_run("R3").node_runs[-1]
        actual = Path(current.result["artifact"]).read_text(encoding="utf-8")
        passed = actual == task.deliverable
        outcome = self.service.artifact("R3", review_task, meta, recorder, artifact_root=self.root,
                                       criterion_results={k: passed for k in meta.criteria},
                                       test_results={k: passed for k in meta.test_ids}, verifier="fixture")
        self.assertEqual(outcome.task.status, TaskStatus.COMPLETED)
        rows = [r for r in self.history.list("R3") if r["stage"] == "ARTIFACT"]
        self.assertEqual([r["attempt_no"] for r in rows], [1, 2])
        self.assertEqual([r["assessment"]["decision"] for r in rows], ["RETURN_TO_P4", "PASS"])
        with self.assertRaises(ValueError):
            self.service.artifact("R3", review_task, meta, recorder, artifact_root=self.root,
                                  criterion_results={}, test_results={}, verifier="fixture")

    def test_mock_never_passes(self):
        graph = self.service.preflight("R4", self.prd, self.planning)
        recorder = RunRecorder(self.journal)
        recorder.start_run("R4", graph.graph_id, graph.version)
        sandbox = SandboxExecutor(recorder, LLMHandler(base_dir=str(self.root), api_key=""), retry_backoff_s=0)
        task = replace(graph.tasks[0], status=TaskStatus.READY)
        sandbox.run_task("R4", task)
        meta = self.plan.metadata[task.task_id]
        result = self.service.artifact("R4", replace(task, status=TaskStatus.REVIEW),
                                       meta, recorder, artifact_root=self.root,
                                       criterion_results=dict.fromkeys(meta.criteria, True),
                                       test_results=dict.fromkeys(meta.test_ids, True), verifier="fixture")
        self.assertEqual(result.assessment.decision, "RETURN_TO_P4")

    def test_p1_p2_p4_controller_chain(self):
        graph = self.service.preflight("R5", self.prd, self.planning)
        recorder = RunRecorder(self.journal)
        recorder.start_run("R5", graph.graph_id, graph.version)
        sandbox = SandboxExecutor(recorder, FileHandler(self.root), retry_backoff_s=0)

        def execute(task):
            actual = sandbox.run_task("R5", task)
            return replace(task, status=TaskStatus(actual.status))

        def review(task):
            meta = self.plan.metadata[task.task_id]
            record = recorder.get_run("R5").node_runs[-1]
            verified = Path(record.result["artifact"]).read_text(encoding="utf-8") == task.deliverable
            return self.service.artifact("R5", task, meta, recorder, artifact_root=self.root,
                                         criterion_results=dict.fromkeys(meta.criteria, verified),
                                         test_results=dict.fromkeys(meta.test_ids, verified),
                                         verifier="integration-fixture").task

        controller = ExecutionController(run_id="R5", graph=graph, execute=execute, review=review,
                                         journal=self.journal)
        controller.start()
        result = controller.run()
        self.assertEqual(result.terminal, ExecutionTerminal.COMPLETED)
        self.assertEqual(len([r for r in self.history.list("R5") if r["stage"] == "ARTIFACT"]), len(graph.tasks))

    def test_ai_review_gateway_protocol(self):
        class Gateway:
            mode = "real"
            def complete(self, system, user):
                return '{"proposals":[{"requirement_id":"REQ-1","normal_case":"valid","boundary_case":"empty","failure_case":"rejected"}],"questions":[]}'
        output = propose_acceptances({"REQ-1": "booking"}, Gateway())
        self.assertEqual(output["status"], "PROPOSED")
        with self.assertRaises(ValueError):
            propose_acceptances({"REQ-2":"booking"}, Gateway())


if __name__ == "__main__":
    unittest.main()
