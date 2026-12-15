"""P2 产品工作流门面：需求讨论 → PRD 冻结 → 规格导入 → PM 规划 → 任务图。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from orchestrator.architecture.models import DesignHandoff, DesignSpec
from orchestrator.decomposer.decomposer import DecompositionResult, decompose
from orchestrator.decomposer.model_gateway import ModelGateway
from orchestrator.decomposer.planning import (
    PlanningResult,
    PmPlanner,
    build_confirmed_spec,
)
from orchestrator.decomposer.requirement import (
    PrdPackage,
    ProductAgent,
    ProposalGenerator,
    RequirementSession,
    ReviewDecision,
)
from orchestrator.decomposer.spec import ConfirmedSpec, parse_confirmed_spec


@dataclass(frozen=True)
class ProductWorkflowResult:
    """从想法到可调度任务图的完整 P2 结果快照。"""

    session: RequirementSession
    spec: ConfirmedSpec
    planning: PlanningResult

    @property
    def decomposition(self) -> DecompositionResult:
        return self.planning.decomposition

    def to_dict(self) -> dict[str, Any]:
        return {
            "requirement_session": self.session.to_dict(),
            "spec": self.spec.to_dict(),
            "planning": self.planning.to_dict(),
        }


class ProductWorkflowService:
    """P2 对外的统一 Python API，供前端、演示与 P6 HTTP 路由调用。"""

    def __init__(
        self,
        *,
        proposal_generator: ProposalGenerator | None = None,
        gateway: ModelGateway | None = None,
        reviewer_ids: tuple[str, ...] = ("independent-reviewer",),
    ) -> None:
        self.product_agent = ProductAgent(
            proposal_generator=proposal_generator,
            reviewer_ids=reviewer_ids,
        )
        self.gateway = gateway or ModelGateway()
        self.planner = PmPlanner()

    def collect_requirements(
        self,
        idea: str,
        *,
        prd_id: str = "PRD-001",
        context: Mapping[str, str] | None = None,
    ) -> RequirementSession:
        return self.product_agent.start_session(idea, prd_id=prd_id, context=context)

    def cross_examine(self, session: RequirementSession) -> RequirementSession:
        return self.product_agent.cross_examine(session)

    def submit_review(
        self,
        session: RequirementSession,
        *,
        decisions: Mapping[str, ReviewDecision | str] | None = None,
    ) -> RequirementSession:
        return self.product_agent.submit_review(session, decisions=decisions)

    def revise(
        self,
        session: RequirementSession,
        feedback: str,
        *,
        operator: str = "product-agent",
    ) -> RequirementSession:
        return self.product_agent.revise(session, feedback, operator=operator)

    def approve_prd(
        self,
        session: RequirementSession,
        *,
        operator: str,
        comment: str = "",
    ) -> RequirementSession:
        return self.product_agent.approve_prd(
            session, operator=operator, comment=comment
        )

    def build_spec(
        self,
        prd: PrdPackage,
        *,
        template_id: str = "TPL-SE-WORKFLOW",
        spec_id: str | None = None,
    ) -> ConfirmedSpec:
        return build_confirmed_spec(prd, template_id=template_id, spec_id=spec_id)

    def import_spec(self, source: Mapping[str, Any] | str | Path) -> ConfirmedSpec:
        """导入已有规格：支持 JSON 文本、JSON 对象或文件路径。"""
        if isinstance(source, Path):
            return parse_confirmed_spec(
                source.read_text(encoding="utf-8")
            )
        if isinstance(source, str):
            candidate = Path(source)
            if len(source) < 4096 and candidate.is_file():
                return parse_confirmed_spec(candidate.read_text(encoding="utf-8"))
        return parse_confirmed_spec(source)

    def plan(
        self,
        prd: PrdPackage,
        spec: ConfirmedSpec,
        *,
        gateway: ModelGateway | None = None,
        design: DesignSpec | None = None,
        handoff: DesignHandoff | None = None,
        pm_owner: str = "pm-p2",
    ) -> PlanningResult:
        decomposition = decompose(spec, gateway or self.gateway)
        return self.planner.build_wbs(
            prd,
            spec,
            decomposition,
            design=design,
            handoff=handoff,
            pm_owner=pm_owner,
        )

    def run_from_idea(
        self,
        idea: str,
        *,
        prd_id: str = "PRD-001",
        operator: str,
        context: Mapping[str, str] | None = None,
        template_id: str = "TPL-SE-WORKFLOW",
        design: DesignSpec | None = None,
        handoff: DesignHandoff | None = None,
        pm_owner: str = "pm-p2",
        review_decisions: Mapping[str, ReviewDecision | str] | None = None,
    ) -> ProductWorkflowResult:
        """一条命令跑通 P2：讨论 → 评审 → 批准 → 规格 → WBS → 任务图。"""
        session = self.collect_requirements(idea, prd_id=prd_id, context=context)
        session = self.cross_examine(session)
        session = self.submit_review(session, decisions=review_decisions)
        session = self.approve_prd(session, operator=operator)
        prd = session.prd
        if prd is None:
            raise RuntimeError("PRD 冻结失败")
        spec = self.build_spec(prd, template_id=template_id)
        planning = self.plan(
            prd,
            spec,
            design=design,
            handoff=handoff,
            pm_owner=pm_owner,
        )
        return ProductWorkflowResult(session=session, spec=spec, planning=planning)
