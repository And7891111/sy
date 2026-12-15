"""P2 PM 规划：Design Spec 签收、分层 WBS、依赖图与需求追溯。

本模块只消费 P1 冻结的 Design Spec / DesignHandoff，不推进任务状态，也不修改
P1 的 TaskGraph 契约。任务级验收与追溯信息保留在 P2 的 TaskPlanningMetadata 中，
可直接转换为 P3 ``PlannedTask`` 所需字段。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from orchestrator.architecture.models import ConfirmedPrd, DesignHandoff, DesignSpec
from orchestrator.decomposer.decomposer import (
    DecompositionResult,
    TaskPlanningMetadata,
    result_to_dict,
)
from orchestrator.decomposer.errors import PlanInvalidError
from orchestrator.decomposer.model_gateway import DEFAULT_STAGES
from orchestrator.decomposer.requirement import PrdPackage
from orchestrator.decomposer.spec import ConfirmedSpec, RequirementSource, SpecStage

PHASE_RULES = (
    ("需求与范围", ("pm", "product", "requirement")),
    ("软件设计", ("architect", "design")),
    ("实现与集成", ("developer", "backend", "frontend", "parser")),
    ("验证与交付", ("tester", "reviewer", "quality-gate", "gatekeeper", "aggregator")),
)


@dataclass(frozen=True)
class HandoffSignoff:
    """P2 PM 对 P1 Design Spec 交接的签收快照。"""

    handoff_id: str
    design_id: str
    design_version: str
    acknowledged_by: str
    requirement_ids: tuple[str, ...]
    acceptance_ids: tuple[str, ...]
    comment: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "handoff_id": self.handoff_id,
            "design_id": self.design_id,
            "design_version": self.design_version,
            "acknowledged_by": self.acknowledged_by,
            "requirement_ids": list(self.requirement_ids),
            "acceptance_ids": list(self.acceptance_ids),
            "comment": self.comment,
        }


@dataclass(frozen=True)
class WbsNode:
    """分层 WBS 节点：阶段 → 工作包 → 任务。"""

    wbs_id: str
    title: str
    level: int
    node_type: str
    parent_id: str = ""
    owner_role: str = ""
    deliverable: str = ""
    task_id: str = ""
    requirement_ids: tuple[str, ...] = ()
    acceptance_ids: tuple[str, ...] = ()
    test_ids: tuple[str, ...] = ()
    acceptance_criteria: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "wbs_id": self.wbs_id,
            "title": self.title,
            "level": self.level,
            "node_type": self.node_type,
            "parent_id": self.parent_id,
            "owner_role": self.owner_role,
            "deliverable": self.deliverable,
            "task_id": self.task_id,
            "requirement_ids": list(self.requirement_ids),
            "acceptance_ids": list(self.acceptance_ids),
            "test_ids": list(self.test_ids),
            "acceptance_criteria": list(self.acceptance_criteria),
            "source_refs": list(self.source_refs),
        }


@dataclass(frozen=True)
class TraceRow:
    """一条需求从来源、任务到验收与测试的追溯行。"""

    requirement_id: str
    title: str
    task_ids: tuple[str, ...]
    acceptance_ids: tuple[str, ...]
    test_ids: tuple[str, ...]
    source_refs: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "requirement_id": self.requirement_id,
            "title": self.title,
            "task_ids": list(self.task_ids),
            "acceptance_ids": list(self.acceptance_ids),
            "test_ids": list(self.test_ids),
            "source_refs": list(self.source_refs),
        }


@dataclass(frozen=True)
class PlanningResult:
    """PM 规划结果：签收、WBS、任务图、追溯矩阵。"""

    prd_id: str
    design_id: str
    template_id: str
    signoff: HandoffSignoff | None
    wbs: tuple[WbsNode, ...]
    decomposition: DecompositionResult
    traceability: tuple[TraceRow, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "prd_id": self.prd_id,
            "design_id": self.design_id,
            "template_id": self.template_id,
            "signoff": self.signoff.to_dict() if self.signoff else None,
            "wbs": [node.to_dict() for node in self.wbs],
            "decomposition": result_to_dict(self.decomposition),
            "traceability": [row.to_dict() for row in self.traceability],
        }


def _dedupe(values: Any) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        return ()
    return tuple(
        dict.fromkeys(str(item).strip() for item in values if str(item).strip())
    )


def _phase_title(role: str) -> str:
    lowered = role.strip().lower()
    for title, roles in PHASE_RULES:
        if lowered in roles:
            return title
    return "验证与交付"


def _requirement_sources(prd: PrdPackage | ConfirmedPrd) -> tuple[RequirementSource, ...]:
    if isinstance(prd, PrdPackage):
        return tuple(
            RequirementSource(
                requirement_id=item.requirement_id,
                title=item.title,
                acceptance_ids=item.acceptance_ids,
                description=item.description,
                priority=item.priority,
                source_refs=item.source_refs,
            )
            for item in prd.requirements
        )
    return tuple(
        RequirementSource(
            requirement_id=item.requirement_id,
            title=item.title,
            acceptance_ids=item.acceptance_ids,
            description=item.description,
            source_refs=(f"prd:{prd.prd_id}",),
        )
        for item in prd.requirements
    )


def build_confirmed_spec(
    prd: PrdPackage | ConfirmedPrd,
    *,
    template_id: str = "TPL-SE-WORKFLOW",
    spec_id: str | None = None,
) -> ConfirmedSpec:
    """把已冻结 PRD 转成可复现的 P2 规格：同一模板，不同 PRD 得到不同阶段。"""
    requirements = _requirement_sources(prd)
    if not requirements:
        raise PlanInvalidError(
            "PRD 缺少需求基线，不能生成规格",
            {"prd_id": prd.prd_id},
            code="NO_REQUIREMENT_BASELINE",
        )

    roles = ("pm", "architect", "developer", "tester", "reviewer")
    stages: list[SpecStage] = []
    previous: list[str] = []
    for index, requirement in enumerate(requirements):
        stage_id = f"S-{index + 1:02d}"
        acceptance = requirement.acceptance_ids or (
            f"AC-{requirement.requirement_id}-01",
        )
        criteria = tuple(
            f"满足 {item} 并可回查证据" for item in acceptance
        )
        stages.append(
            SpecStage(
                stage_id=stage_id,
                name=requirement.title,
                role=roles[min(index, len(roles) - 1)],
                deliverable=f"{requirement.title}交付物",
                depends_on=tuple(previous),
                priority=requirement.priority,
                acceptance_criteria=criteria,
                requirement_ids=(requirement.requirement_id,),
                acceptance_ids=acceptance,
                test_ids=(f"TEST-{requirement.requirement_id}",),
                source_refs=(
                    f"prd:{prd.prd_id}",
                    *requirement.source_refs,
                ),
                wbs_id=f"WBS-{requirement.requirement_id}",
            )
        )
        previous.append(stage_id)

    all_requirement_ids = tuple(item.requirement_id for item in requirements)
    all_acceptance_ids = tuple(
        acceptance for item in requirements for acceptance in item.acceptance_ids
    )
    stages.append(
        SpecStage(
            stage_id="S-REVIEW",
            name="独立评审与交付",
            role="reviewer",
            deliverable="评审结论与追溯报告",
            depends_on=tuple(previous),
            priority=90,
            acceptance_criteria=("所有验收条件都有证据引用",),
            requirement_ids=all_requirement_ids,
            acceptance_ids=all_acceptance_ids,
            test_ids=tuple(
                f"TEST-{item.requirement_id}" for item in requirements
            ),
            source_refs=(f"prd:{prd.prd_id}",),
            wbs_id="WBS-REVIEW",
        )
    )

    if isinstance(prd, PrdPackage):
        description = (
            f"{prd.title}；目标用户：{'、'.join(prd.target_users)}；"
            f"范围：{'、'.join(prd.scope[:3])}"
        )
        context = {
            "prd_id": prd.prd_id,
            "prd_version": prd.version,
            "template_id": template_id,
        }
    else:
        description = prd.title
        context = {"prd_id": prd.prd_id, "prd_version": prd.version}

    return ConfirmedSpec(
        spec_id=spec_id or f"SPEC-{prd.prd_id}",
        title=f"{prd.title}规格",
        description=description,
        stages=tuple(stages),
        context=context,
        template_id=template_id,
        requirements=requirements,
    )


class PmPlanner:
    """PM 签收与规划服务。"""

    def sign_handoff(
        self,
        handoff: DesignHandoff,
        *,
        pm_owner: str,
        comment: str = "",
    ) -> HandoffSignoff:
        """校验 P1 交接已由 PM 签收，并保留原始需求与验收编号。"""
        if not str(pm_owner).strip():
            raise PlanInvalidError(
                "PM 签收必须记录操作者",
                {"handoff_id": handoff.handoff_id},
                code="PM_OWNER_REQUIRED",
            )
        if not handoff.acknowledged:
            raise PlanInvalidError(
                "Design Spec 尚未由 PM 签收，不能生成 WBS",
                {"handoff_id": handoff.handoff_id},
                code="HANDOFF_NOT_ACKNOWLEDGED",
                http_status=409,
            )
        if handoff.acknowledged_by != str(pm_owner).strip():
            raise PlanInvalidError(
                "签收人与当前 PM 不一致",
                {
                    "handoff_id": handoff.handoff_id,
                    "acknowledged_by": handoff.acknowledged_by,
                },
                code="PM_OWNER_MISMATCH",
                http_status=409,
            )
        return HandoffSignoff(
            handoff_id=handoff.handoff_id,
            design_id=handoff.design_id,
            design_version=handoff.design_version,
            acknowledged_by=str(pm_owner).strip(),
            requirement_ids=tuple(handoff.requirement_ids),
            acceptance_ids=tuple(
                dict.fromkeys(
                    item.acceptance_id for item in handoff.acceptance_mappings
                )
            ),
            comment=str(comment).strip(),
        )

    def build_wbs(
        self,
        prd: PrdPackage | ConfirmedPrd,
        spec: ConfirmedSpec,
        decomposition: DecompositionResult,
        *,
        design: DesignSpec | None = None,
        handoff: DesignHandoff | None = None,
        pm_owner: str = "pm-p2",
    ) -> PlanningResult:
        """生成分层 WBS 与需求追溯矩阵，不修改任务图或任务状态。"""
        signoff = self.sign_handoff(handoff, pm_owner=pm_owner) if handoff else None
        prd_requirements = _requirement_sources(prd)
        spec_requirements = spec.requirements
        if not prd_requirements:
            prd_requirements = spec_requirements
        if not prd_requirements:
            raise PlanInvalidError(
                "缺少需求基线，不能生成 WBS",
                {"spec_id": spec.spec_id},
                code="NO_REQUIREMENT_BASELINE",
            )

        requirement_by_id = {
            item.requirement_id: item for item in prd_requirements
        }
        for item in spec_requirements:
            requirement_by_id.setdefault(item.requirement_id, item)

        handoff_ids = set(signoff.requirement_ids) if signoff else set()
        unknown_handoff_ids = sorted(handoff_ids - requirement_by_id.keys())
        if unknown_handoff_ids:
            raise PlanInvalidError(
                "Design Spec 引入了 PRD 之外的需求编号",
                {"requirement_ids": unknown_handoff_ids},
                code="UNKNOWN_REQUIREMENT",
            )

        stages = spec.stages or DEFAULT_STAGES
        metadata_by_stage: dict[str, TaskPlanningMetadata] = {}
        metadata_by_task: dict[str, TaskPlanningMetadata] = decomposition.task_metadata
        for metadata in metadata_by_task.values():
            if metadata.source_stage_id:
                metadata_by_stage[metadata.source_stage_id] = metadata
        task_by_title = {task.title: task for task in decomposition.graph.tasks}

        stage_contexts: list[dict[str, Any]] = []
        for index, stage in enumerate(stages, start=1):
            task = task_by_title.get(stage.name)
            if task is None and index <= len(decomposition.graph.tasks):
                task = decomposition.graph.tasks[index - 1]
            if task is None:
                raise PlanInvalidError(
                    f"阶段 {stage.stage_id} 没有对应任务",
                    {"stage_id": stage.stage_id},
                    code="STAGE_WITHOUT_TASK",
                )
            metadata = metadata_by_stage.get(
                stage.stage_id, metadata_by_task.get(task.task_id, TaskPlanningMetadata())
            )
            requirement_ids = _dedupe(
                stage.requirement_ids + metadata.requirement_ids
            )
            if not requirement_ids and len(requirement_by_id) == 1:
                requirement_ids = tuple(requirement_by_id)
            acceptance_ids = _dedupe(
                stage.acceptance_ids
                + metadata.acceptance_ids
                + tuple(
                    acceptance
                    for req_id in requirement_ids
                    for acceptance in requirement_by_id.get(
                        req_id, RequirementSource(req_id, req_id)
                    ).acceptance_ids
                )
            )
            test_ids = _dedupe(stage.test_ids + metadata.test_ids)
            if not test_ids:
                test_ids = (f"TEST-{task.task_id}",)
            criteria = _dedupe(stage.acceptance_criteria + metadata.acceptance_criteria)
            if not criteria:
                criteria = (f"产出 {task.deliverable or task.title} 且可回查来源",)
            source_refs = _dedupe(
                stage.source_refs
                + metadata.source_refs
                + tuple(
                    ref
                    for req_id in requirement_ids
                    for ref in requirement_by_id.get(
                        req_id, RequirementSource(req_id, req_id)
                    ).source_refs
                )
            )
            if design:
                source_refs += (f"design:{design.design_id}@{design.version}",)
            if signoff:
                source_refs += (f"handoff:{signoff.handoff_id}",)
            stage_contexts.append(
                {
                    "stage": stage,
                    "task": task,
                    "requirement_ids": requirement_ids,
                    "acceptance_ids": acceptance_ids,
                    "test_ids": test_ids,
                    "criteria": criteria,
                    "source_refs": _dedupe(source_refs),
                }
            )

        phase_ids: dict[str, str] = {}
        phase_requirements: dict[str, set[str]] = {}
        nodes: list[WbsNode] = []
        for context in stage_contexts:
            stage: SpecStage = context["stage"]
            phase_title = _phase_title(stage.role)
            if phase_title not in phase_ids:
                phase_id = f"WBS-{prd.prd_id}-P{len(phase_ids) + 1:02d}"
                phase_ids[phase_title] = phase_id
                phase_requirements[phase_id] = set()
            phase_id = phase_ids[phase_title]
            phase_requirements[phase_id].update(context["requirement_ids"])

        for title, phase_id in phase_ids.items():
            nodes.append(
                WbsNode(
                    wbs_id=phase_id,
                    title=title,
                    level=1,
                    node_type="PHASE",
                    owner_role="pm",
                    deliverable=f"{title}阶段交付物",
                    requirement_ids=tuple(sorted(phase_requirements[phase_id])),
                    source_refs=(f"prd:{prd.prd_id}",),
                )
            )

        for context in stage_contexts:
            stage: SpecStage = context["stage"]
            task = context["task"]
            phase_id = phase_ids[_phase_title(stage.role)]
            stage_wbs_id = stage.wbs_id or f"WBS-{stage.stage_id}"
            nodes.append(
                WbsNode(
                    wbs_id=stage_wbs_id,
                    title=stage.name,
                    level=2,
                    node_type="WORK_PACKAGE",
                    parent_id=phase_id,
                    owner_role=stage.role,
                    deliverable=stage.deliverable or task.deliverable,
                    requirement_ids=context["requirement_ids"],
                    acceptance_ids=context["acceptance_ids"],
                    test_ids=context["test_ids"],
                    acceptance_criteria=context["criteria"],
                    source_refs=context["source_refs"],
                )
            )
            task_wbs_id = f"{stage_wbs_id}-{task.task_id}"
            nodes.append(
                WbsNode(
                    wbs_id=task_wbs_id,
                    title=task.title,
                    level=3,
                    node_type="TASK",
                    parent_id=stage_wbs_id,
                    owner_role=task.role,
                    deliverable=task.deliverable,
                    task_id=task.task_id,
                    requirement_ids=context["requirement_ids"],
                    acceptance_ids=context["acceptance_ids"],
                    test_ids=context["test_ids"],
                    acceptance_criteria=context["criteria"],
                    source_refs=context["source_refs"],
                )
            )

        traceability: list[TraceRow] = []
        covered: set[str] = set()
        for requirement in requirement_by_id.values():
            rows = [
                context
                for context in stage_contexts
                if requirement.requirement_id in context["requirement_ids"]
            ]
            covered.update(requirement.requirement_id for _ in rows)
            traceability.append(
                TraceRow(
                    requirement_id=requirement.requirement_id,
                    title=requirement.title,
                    task_ids=tuple(dict.fromkeys(item["task"].task_id for item in rows)),
                    acceptance_ids=_dedupe(
                        requirement.acceptance_ids
                        + tuple(
                            acceptance
                            for row in rows
                            for acceptance in row["acceptance_ids"]
                        )
                    ),
                    test_ids=_dedupe(
                        tuple(
                            test_id
                            for row in rows
                            for test_id in row["test_ids"]
                        )
                    ),
                    source_refs=_dedupe(
                        requirement.source_refs
                        + tuple(
                            ref
                            for row in rows
                            for ref in row["source_refs"]
                        )
                    ),
                )
            )
        uncovered = sorted(requirement_by_id.keys() - covered)
        if uncovered:
            raise PlanInvalidError(
                "存在未映射到任务的需求编号",
                {"requirement_ids": uncovered},
                code="REQUIREMENT_NOT_COVERED",
            )

        return PlanningResult(
            prd_id=prd.prd_id,
            design_id=design.design_id if design else (handoff.design_id if handoff else ""),
            template_id=spec.template_id,
            signoff=signoff,
            wbs=tuple(nodes),
            decomposition=decomposition,
            traceability=tuple(traceability),
        )
