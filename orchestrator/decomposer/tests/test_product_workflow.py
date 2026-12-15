"""P2 作业3单元测试：需求讨论、PRD 冻结、PM 规划与任务追溯。"""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path

from orchestrator.architecture.models import AcceptanceMapping, DesignHandoff
from orchestrator.decomposer.decomposer import decompose, result_to_dict, to_p3_plan_payload
from orchestrator.decomposer.errors import PlanInvalidError, SpecInvalidError
from orchestrator.decomposer.model_gateway import ModelGateway
from orchestrator.decomposer.planning import PmPlanner
from orchestrator.decomposer.requirement import (
    PrdPackage,
    PrdRequirement,
    ReviewDecision,
)
from orchestrator.decomposer.service import ProductWorkflowService
from orchestrator.decomposer.spec import parse_confirmed_spec
from orchestrator.quality.gate import Plan, PlannedTask, assess_plan

SAMPLES_DIR = Path(__file__).parent.parent / "samples"


def _load_spec(name: str):
    return parse_confirmed_spec((SAMPLES_DIR / name).read_text(encoding="utf-8"))


def _prd_from_spec(spec) -> PrdPackage:
    return PrdPackage(
        prd_id=spec.context.get("prd_id") or f"PRD-{spec.spec_id}",
        version="1.0",
        title=spec.title,
        target_users=("目标用户",),
        scope=tuple(item.title for item in spec.requirements),
        priorities=("按编号顺序实现",),
        open_questions=(),
        acceptance_criteria=tuple(
            acceptance
            for item in spec.requirements
            for acceptance in item.acceptance_ids
        ),
        requirements=tuple(
            PrdRequirement(
                requirement_id=item.requirement_id,
                title=item.title,
                description=item.description,
                acceptance_ids=item.acceptance_ids,
                priority=item.priority,
                source_refs=item.source_refs,
            )
            for item in spec.requirements
        ),
        source_refs=(f"spec:{spec.spec_id}",),
    )


class RequirementPanelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = ProductWorkflowService(gateway=ModelGateway(api_key=None))

    def test_five_role_independent_proposals(self) -> None:
        session = self.service.collect_requirements(
            "搭建在线需求讨论与任务编排工作台",
            prd_id="PRD-PANEL",
            context={"target_users": "产品团队、架构师"},
        )
        self.assertEqual(
            [item.role for item in session.proposals],
            ["pm", "architect", "developer", "tester", "ux"],
        )
        self.assertEqual(session.critiques, ())
        self.assertTrue(all(item.target_users for item in session.proposals))

    def test_cross_examination_and_revision_keep_sources(self) -> None:
        session = self.service.collect_requirements("内容社区审核工作流")
        session = self.service.cross_examine(session)
        self.assertEqual(len(session.critiques), 5)
        self.assertEqual(len(session.disagreements), 5)
        self.assertTrue(all(item.source_refs for item in session.critiques))

        rejected = self.service.submit_review(
            session,
            decisions={"independent-reviewer": ReviewDecision.REQUEST_CHANGES},
        )
        self.assertEqual(rejected.status, "CHANGES_REQUESTED")
        revised = self.service.revise(rejected, "补充验收条件与异常状态")
        self.assertEqual(revised.revision_no, 2)
        self.assertEqual(len(revised.change_notes), 1)
        self.assertEqual(len(revised.review_decisions), 1)

    def test_prd_requires_review_and_human_approval(self) -> None:
        session = self.service.collect_requirements("聊天助手工作流")
        with self.assertRaises(SpecInvalidError) as ctx:
            self.service.approve_prd(session, operator="user-1")
        self.assertEqual(ctx.exception.code, "PRD_NOT_REVIEWED")

        session = self.service.cross_examine(session)
        session = self.service.submit_review(session)
        session = self.service.approve_prd(session, operator="user-1")
        self.assertEqual(session.status, "APPROVED")
        self.assertIsNotNone(session.prd)
        assert session.prd is not None
        self.assertEqual(session.prd.version, "1.0")
        self.assertEqual(session.approval.operator if session.approval else "", "user-1")
        self.assertEqual(len(session.prd.requirements), 4)
        self.assertTrue(session.prd.source_refs)


class PlanningAndTraceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.service = ProductWorkflowService(gateway=ModelGateway(api_key=None))

    def test_two_specs_same_template_produce_different_wbs(self) -> None:
        chat_spec = _load_spec("spec-chat-001.json")
        community_spec = _load_spec("spec-content-community-001.json")
        self.assertEqual(chat_spec.template_id, community_spec.template_id)

        chat_plan = self.service.plan(_prd_from_spec(chat_spec), chat_spec)
        community_plan = self.service.plan(
            _prd_from_spec(community_spec), community_spec
        )

        chat_titles = [node.title for node in chat_plan.wbs if node.level == 3]
        community_titles = [node.title for node in community_plan.wbs if node.level == 3]
        self.assertNotEqual(chat_titles, community_titles)
        chat_acceptance = {
            acceptance
            for row in chat_plan.traceability
            for acceptance in row.acceptance_ids
        }
        community_acceptance = {
            acceptance
            for row in community_plan.traceability
            for acceptance in row.acceptance_ids
        }
        self.assertNotEqual(chat_acceptance, community_acceptance)
        self.assertTrue(
            any(acceptance.startswith("AC-CHAT") for acceptance in chat_acceptance)
        )
        self.assertTrue(
            any(
                acceptance.startswith("AC-COMMUNITY")
                for acceptance in community_acceptance
            )
        )

    def test_each_task_has_traceable_requirement_source(self) -> None:
        spec = _load_spec("spec-content-community-001.json")
        result = decompose(spec, ModelGateway(api_key=None))
        payload = result_to_dict(result)
        for task in payload["tasks"]:
            planning = task["planning"]
            self.assertTrue(planning["requirement_ids"])
            self.assertTrue(planning["acceptance_criteria"])
            self.assertTrue(planning["test_ids"])
            self.assertTrue(planning["source_refs"])

        required_ids = tuple(item.requirement_id for item in spec.requirements)
        planned_tasks = {
            task_id: PlannedTask(**fields)
            for task_id, fields in to_p3_plan_payload(result).items()
        }
        assessment = assess_plan(Plan(result.graph, required_ids, planned_tasks))
        self.assertEqual(assessment.decision, "PASS")

    def test_import_existing_spec_from_path(self) -> None:
        imported = self.service.import_spec(SAMPLES_DIR / "spec-chat-001.json")
        self.assertEqual(imported.spec_id, "SPEC-CHAT-001")
        self.assertEqual(imported.template_id, "TPL-SE-WORKFLOW")

    def test_unacknowledged_design_handoff_blocks_planning(self) -> None:
        spec = _load_spec("spec-chat-001.json")
        prd = _prd_from_spec(spec)
        handoff = DesignHandoff(
            handoff_id="HO-TEST",
            design_id="DS-TEST",
            design_version="1.0",
            prd_id=prd.prd_id,
            prd_version=prd.version,
            requirement_ids=tuple(item.requirement_id for item in prd.requirements),
            acceptance_mappings=tuple(
                AcceptanceMapping(
                    requirement_id=item.requirement_id,
                    acceptance_id=acceptance,
                    module_ids=(f"MOD-{item.requirement_id}",),
                    interface_ids=(),
                    evidence="design.md",
                )
                for item in prd.requirements
                for acceptance in item.acceptance_ids
            ),
            sent_at="2026-11-28T00:00:00Z",
        )
        with self.assertRaises(PlanInvalidError) as ctx:
            self.service.plan(prd, spec, handoff=handoff, pm_owner="pm-p2")
        self.assertEqual(ctx.exception.code, "HANDOFF_NOT_ACKNOWLEDGED")

        acknowledged = replace(
            handoff,
            acknowledged_at="2026-11-28T00:01:00Z",
            acknowledged_by="pm-p2",
        )
        signoff = PmPlanner().sign_handoff(acknowledged, pm_owner="pm-p2")
        self.assertEqual(signoff.acknowledged_by, "pm-p2")
        self.assertEqual(len(signoff.acceptance_ids), 4)

    def test_run_from_idea_returns_full_p2_snapshot(self) -> None:
        result = self.service.run_from_idea(
            "为项目团队提供在线需求讨论与任务编排能力",
            prd_id="PRD-E2E",
            operator="user-1",
            context={"target_users": "项目团队"},
        )
        self.assertEqual(result.session.status, "APPROVED")
        self.assertEqual(result.planning.decomposition.mode, "mock")
        self.assertGreaterEqual(len(result.planning.wbs), 6)
        self.assertTrue(all(row.task_ids for row in result.planning.traceability))
        self.assertEqual(
            result.spec.template_id,
            "TPL-SE-WORKFLOW",
        )


if __name__ == "__main__":
    unittest.main()
