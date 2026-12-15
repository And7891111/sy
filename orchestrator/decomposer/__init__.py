"""P2 产品 Agent 与分解服务：需求讨论 / PRD / PM 规划 / 任务图。"""

from orchestrator.decomposer.decomposer import (
    DecompositionResult,
    TaskPlanningMetadata,
    decompose,
    extract_planning_metadata,
    plan_to_graph,
    result_to_dict,
    to_p3_plan_payload,
)
from orchestrator.decomposer.errors import (
    DecomposerError,
    GraphRejectedError,
    PlanInvalidError,
    ProviderError,
    SpecInvalidError,
)
from orchestrator.decomposer.model_gateway import (
    DecompositionPlan,
    ModelGateway,
    mock_plan,
)
from orchestrator.decomposer.planning import (
    HandoffSignoff,
    PlanningResult,
    PmPlanner,
    TraceRow,
    WbsNode,
    build_confirmed_spec,
)
from orchestrator.decomposer.requirement import (
    Critique,
    Disagreement,
    HumanApproval,
    PrdPackage,
    PrdRequirement,
    ProductAgent,
    RequirementSession,
    ReviewDecision,
    ReviewOpinion,
    RoleProposal,
)
from orchestrator.decomposer.service import (
    ProductWorkflowResult,
    ProductWorkflowService,
)
from orchestrator.decomposer.spec import (
    ConfirmedSpec,
    RequirementSource,
    SpecInvalidError as SpecError,
    SpecStage,
    parse_confirmed_spec,
    spec_to_dict,
)

__all__ = [
    "ConfirmedSpec",
    "Critique",
    "DecomposerError",
    "DecompositionPlan",
    "DecompositionResult",
    "Disagreement",
    "GraphRejectedError",
    "HandoffSignoff",
    "HumanApproval",
    "ModelGateway",
    "PlanInvalidError",
    "PlanningResult",
    "PmPlanner",
    "PrdPackage",
    "PrdRequirement",
    "ProductAgent",
    "ProductWorkflowResult",
    "ProductWorkflowService",
    "ProviderError",
    "RequirementSession",
    "RequirementSource",
    "ReviewDecision",
    "ReviewOpinion",
    "RoleProposal",
    "SpecError",
    "SpecInvalidError",
    "SpecStage",
    "TaskPlanningMetadata",
    "TraceRow",
    "WbsNode",
    "build_confirmed_spec",
    "decompose",
    "extract_planning_metadata",
    "mock_plan",
    "parse_confirmed_spec",
    "plan_to_graph",
    "result_to_dict",
    "spec_to_dict",
    "to_p3_plan_payload",
]
