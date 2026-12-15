"""P2 产品 Agent：需求讨论、交叉质疑、独立评审、人工批准与 PRD 基线。

默认实现是确定性的离线规则版：无 API 密钥也能完整演示五角色独立提案、
质疑、分歧汇总、修订留痕与冻结 PRD。需要真实模型时，可通过
``proposal_generator`` 注入生成器；所有产出仍经过同一评审与批准门禁。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Callable, Mapping

from orchestrator.architecture.models import ConfirmedPrd, RequirementRef
from orchestrator.decomposer.errors import SpecInvalidError

PROPOSAL_ROLES = ("pm", "architect", "developer", "tester", "ux")
ROLE_LABELS = {
    "pm": "产品",
    "architect": "架构",
    "developer": "开发",
    "tester": "测试质量",
    "ux": "体验设计",
}

ProposalGenerator = Callable[[str, str, Mapping[str, str]], Mapping[str, Any]]


class ReviewDecision(str, Enum):
    APPROVE = "APPROVE"
    REQUEST_CHANGES = "REQUEST_CHANGES"


@dataclass(frozen=True)
class RoleProposal:
    """角色的独立提案，生成时不得参考其他角色的意见。"""

    role: str
    target_users: tuple[str, ...]
    scope: tuple[str, ...]
    priorities: tuple[str, ...]
    open_questions: tuple[str, ...]
    constraints: tuple[str, ...] = ()
    source: str = "product-agent:default"

    def to_dict(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "role_label": ROLE_LABELS.get(self.role, self.role),
            "target_users": list(self.target_users),
            "scope": list(self.scope),
            "priorities": list(self.priorities),
            "open_questions": list(self.open_questions),
            "constraints": list(self.constraints),
            "source": self.source,
        }


@dataclass(frozen=True)
class Critique:
    """交叉质疑记录，保留意见来源与建议修复。"""

    critique_id: str
    author_role: str
    target_role: str
    severity: str
    concern: str
    reason: str
    suggested_fix: str
    source_refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "critique_id": self.critique_id,
            "author_role": self.author_role,
            "target_role": self.target_role,
            "severity": self.severity,
            "concern": self.concern,
            "reason": self.reason,
            "suggested_fix": self.suggested_fix,
            "source_refs": list(self.source_refs),
        }


@dataclass(frozen=True)
class Disagreement:
    """分歧汇总：保留双方立场、解决方式与来源。"""

    disagreement_id: str
    topic: str
    positions: tuple[str, ...]
    resolution: str
    source_refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "disagreement_id": self.disagreement_id,
            "topic": self.topic,
            "positions": list(self.positions),
            "resolution": self.resolution,
            "source_refs": list(self.source_refs),
        }


@dataclass(frozen=True)
class ReviewOpinion:
    """独立评审意见，区别于产品 Agent 自己的提案。"""

    reviewer_id: str
    decision: ReviewDecision
    reasons: tuple[str, ...]
    source_refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "reviewer_id": self.reviewer_id,
            "decision": self.decision.value,
            "reasons": list(self.reasons),
            "source_refs": list(self.source_refs),
        }


@dataclass(frozen=True)
class HumanApproval:
    """人工批准记录：PRD 冻结前必须存在。"""

    operator: str
    decision: str
    comment: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "operator": self.operator,
            "decision": self.decision,
            "comment": self.comment,
        }


@dataclass(frozen=True)
class PrdRequirement:
    """P2 需求条目，保留原始编号和验收编号。"""

    requirement_id: str
    title: str
    description: str
    acceptance_ids: tuple[str, ...]
    priority: int = 100
    source_refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "requirement_id": self.requirement_id,
            "title": self.title,
            "description": self.description,
            "acceptance_ids": list(self.acceptance_ids),
            "priority": self.priority,
            "source_refs": list(self.source_refs),
        }


@dataclass(frozen=True)
class PrdPackage:
    """冻结的 PRD：包含 P1 所需最小基线以及 P2 的讨论与来源留痕。"""

    prd_id: str
    version: str
    title: str
    target_users: tuple[str, ...]
    scope: tuple[str, ...]
    priorities: tuple[str, ...]
    open_questions: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    requirements: tuple[PrdRequirement, ...]
    source_refs: tuple[str, ...] = ()
    change_notes: tuple[str, ...] = ()

    def to_confirmed_prd(self) -> ConfirmedPrd:
        """转换为 P1 架构 Agent 的不可变输入，不改写任何编号。"""
        return ConfirmedPrd(
            prd_id=self.prd_id,
            version=self.version,
            title=self.title,
            requirements=tuple(
                RequirementRef(
                    requirement_id=item.requirement_id,
                    title=item.title,
                    acceptance_ids=item.acceptance_ids,
                    description=item.description,
                )
                for item in self.requirements
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "prd_id": self.prd_id,
            "version": self.version,
            "title": self.title,
            "target_users": list(self.target_users),
            "scope": list(self.scope),
            "priorities": list(self.priorities),
            "open_questions": list(self.open_questions),
            "acceptance_criteria": list(self.acceptance_criteria),
            "requirements": [item.to_dict() for item in self.requirements],
            "source_refs": list(self.source_refs),
            "change_notes": list(self.change_notes),
        }


@dataclass(frozen=True)
class RequirementSession:
    """一次需求讨论的完整、可回放状态。"""

    idea: str
    context: dict[str, str]
    revision_no: int
    status: str
    proposals: tuple[RoleProposal, ...] = ()
    critiques: tuple[Critique, ...] = ()
    disagreements: tuple[Disagreement, ...] = ()
    review_decisions: tuple[ReviewOpinion, ...] = ()
    approval: HumanApproval | None = None
    prd: PrdPackage | None = None
    change_notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "idea": self.idea,
            "context": dict(self.context),
            "revision_no": self.revision_no,
            "status": self.status,
            "proposals": [item.to_dict() for item in self.proposals],
            "critiques": [item.to_dict() for item in self.critiques],
            "disagreements": [item.to_dict() for item in self.disagreements],
            "review_decisions": [item.to_dict() for item in self.review_decisions],
            "approval": self.approval.to_dict() if self.approval else None,
            "prd": self.prd.to_dict() if self.prd else None,
            "change_notes": list(self.change_notes),
        }


def _dedupe(values: Any) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        return ()
    return tuple(
        dict.fromkeys(str(item).strip() for item in values if str(item).strip())
    )


def _from_mapping(data: Mapping[str, Any], key: str) -> tuple[str, ...]:
    return _dedupe(data.get(key) or ())


class ProductAgent:
    """五角色需求讨论与 PRD 基线生成。"""

    def __init__(
        self,
        proposal_generator: ProposalGenerator | None = None,
        reviewer_ids: tuple[str, ...] = ("independent-reviewer",),
    ) -> None:
        self._generator = proposal_generator
        self._reviewer_ids = reviewer_ids or ("independent-reviewer",)

    def start_session(
        self,
        idea: str,
        *,
        prd_id: str = "PRD-001",
        context: Mapping[str, str] | None = None,
    ) -> RequirementSession:
        """启动一次需求会话，先生成五份互不包含他人观点的独立提案。"""
        if not str(idea).strip():
            raise SpecInvalidError(
                "需求想法不能为空",
                {"field": "idea"},
                code="IDEA_EMPTY",
                http_status=400,
            )
        idea = str(idea).strip()
        context = {str(k): str(v) for k, v in (context or {}).items()}
        context.setdefault("prd_id", prd_id)
        proposals = tuple(
            self._generate_proposal(role, idea, context) for role in PROPOSAL_ROLES
        )
        return RequirementSession(
            idea=idea,
            context=context,
            revision_no=1,
            status="DRAFT",
            proposals=proposals,
        )

    def _generate_proposal(
        self,
        role: str,
        idea: str,
        context: Mapping[str, str],
    ) -> RoleProposal:
        if self._generator is not None:
            data = self._generator(role, idea, dict(context))
            if not isinstance(data, Mapping):
                raise SpecInvalidError(
                    f"角色 {role} 的生成器必须返回对象",
                    {"role": role},
                    code="PROPOSAL_INVALID",
                    http_status=422,
                )
            return RoleProposal(
                role=role,
                target_users=_from_mapping(data, "target_users"),
                scope=_from_mapping(data, "scope"),
                priorities=_from_mapping(data, "priorities"),
                open_questions=_from_mapping(data, "open_questions"),
                constraints=_from_mapping(data, "constraints"),
                source=str(data.get("source") or f"generator:{role}"),
            )

        users = _dedupe(context.get("target_users", "").split("、")) or (
            "使用该工作流的项目团队",
        )
        summary = idea if len(idea) <= 80 else idea[:79] + "…"
        defaults: dict[str, tuple[tuple[str, ...], ...]] = {
            "pm": (
                users,
                (summary, "人工确认与需求基线冻结"),
                ("先打通主链路", "保证需求与验收编号可追溯"),
                ("输入边界和成功标准由谁确认？",),
                ("范围外内容不得进入冻结 PRD",),
            ),
            "architect": (
                users,
                ("模块边界与接口契约", "需求到验收的映射"),
                ("先定义稳定接口", "保留原需求与验收编号"),
                ("已有规格是否需要导入？",),
                ("模块依赖必须可校验",),
            ),
            "developer": (
                users,
                ("按角色产出代码或补丁", "统一 AI API 与验证工具接入"),
                ("优先复用现成能力", "隔离工作区执行"),
                ("模型调用失败时如何重试？",),
                ("密钥只能通过后端环境配置",),
            ),
            "tester": (
                users,
                ("可验证的验收条件", "失败证据与复检记录"),
                ("先定义可判定用例", "区分计划覆盖与实际结果"),
                ("首次失败如何与重试结果关联？",),
                ("证据缺失时给出具体缺项",),
            ),
            "ux": (
                users,
                ("用户路径与页面状态", "异常反馈与人工审批入口"),
                ("先保证状态可见", "关键操作需要人工确认"),
                ("暂停和回退时用户看到什么？",),
                ("失败节点必须能跳回证据",),
            ),
        }
        target_users, scope, priorities, questions, constraints = defaults[role]
        return RoleProposal(
            role=role,
            target_users=target_users,
            scope=scope,
            priorities=priorities,
            open_questions=questions,
            constraints=constraints,
        )

    def cross_examine(self, session: RequirementSession) -> RequirementSession:
        """五角色交叉质疑，并把每条意见保留为可回查的来源。"""
        if session.status not in {"DRAFT", "DISCUSSING"} or not session.proposals:
            raise SpecInvalidError(
                "只有讨论中的需求会话可以交叉质疑",
                {"status": session.status},
                code="SESSION_STATUS_INVALID",
                http_status=409,
            )
        proposals = {item.role: item for item in session.proposals}
        rules = (
            ("architect", "pm", "HIGH", "范围与模块边界未对齐", "缺少明确的模块边界会让后续设计无法验收", "补充模块边界与输入输出契约"),
            ("tester", "pm", "HIGH", "验收条件不可验证", "范围描述缺少可判定的验收条件", "为每条范围补充可验证的验收条件"),
            ("developer", "architect", "MEDIUM", "实现依赖未明确", "接口依赖与执行顺序尚未写清", "明确依赖顺序与失败时的回退路径"),
            ("ux", "developer", "MEDIUM", "异常状态不可见", "缺少暂停、失败和审批时的页面反馈", "补充异常状态与人工操作反馈"),
            ("pm", "tester", "LOW", "边界用例缺少优先级", "边界用例较多时需要先排序", "按核心路径优先排序边界用例"),
        )
        critiques: list[Critique] = []
        disagreements: list[Disagreement] = []
        for index, (author, target, severity, concern, reason, fix) in enumerate(rules, start=1):
            critique = Critique(
                critique_id=f"C-{session.revision_no:02d}-{index:02d}",
                author_role=author,
                target_role=target,
                severity=severity,
                concern=concern,
                reason=reason,
                suggested_fix=fix,
                source_refs=(
                    f"proposal:{target}",
                    f"proposal:{author}",
                ),
            )
            critiques.append(critique)
            target_field = "scope" if severity == "HIGH" else "constraints"
            target_value = "；".join(getattr(proposals[target], target_field)) or "（未填写）"
            disagreements.append(
                Disagreement(
                    disagreement_id=f"D-{session.revision_no:02d}-{index:02d}",
                    topic=concern,
                    positions=(f"{target}: {target_value}", f"{author}: {reason}"),
                    resolution=f"吸收{ROLE_LABELS.get(author, author)}意见：{fix}",
                    source_refs=critique.source_refs + (critique.critique_id,),
                )
            )
        return replace(
            session,
            status="DISCUSSING",
            critiques=tuple(critiques),
            disagreements=tuple(disagreements),
        )

    def submit_review(
        self,
        session: RequirementSession,
        *,
        decisions: Mapping[str, ReviewDecision | str] | None = None,
    ) -> RequirementSession:
        """独立评审；评审与产品 Agent 的讨论结论分离。"""
        if session.status != "DISCUSSING":
            raise SpecInvalidError(
                "必须先完成交叉质疑才能提交独立评审",
                {"status": session.status},
                code="SESSION_STATUS_INVALID",
                http_status=409,
            )
        decisions = decisions or {}
        opinions: list[ReviewOpinion] = []
        for reviewer_id in self._reviewer_ids:
            raw_decision = decisions.get(reviewer_id, ReviewDecision.APPROVE)
            if isinstance(raw_decision, ReviewDecision):
                decision = raw_decision
            else:
                decision = ReviewDecision(str(raw_decision).strip().upper())
            if decision is ReviewDecision.APPROVE:
                reasons = (
                    "五角色提案完整",
                    f"记录 {len(session.critiques)} 条质疑与 {len(session.disagreements)} 条分歧",
                    "目标用户、范围、优先级和待澄清问题均可回查",
                )
            else:
                reasons = (
                    "提案缺少可验证的验收条件或来源留痕",
                    "请补充修订说明后重新提交独立评审",
                )
            opinions.append(
                ReviewOpinion(
                    reviewer_id=reviewer_id,
                    decision=decision,
                    reasons=reasons,
                    source_refs=tuple(
                        item.critique_id for item in session.critiques[:3]
                    ),
                )
            )
        approved = all(
            item.decision is ReviewDecision.APPROVE for item in opinions
        )
        return replace(
            session,
            status="REVIEW_APPROVED" if approved else "CHANGES_REQUESTED",
            review_decisions=(*session.review_decisions, *opinions),
            approval=None if approved else session.approval,
        )

    def revise(
        self,
        session: RequirementSession,
        feedback: str,
        *,
        operator: str = "product-agent",
    ) -> RequirementSession:
        """评审退回后修订，保留上一轮提案、意见和修订说明。"""
        if not str(feedback).strip():
            raise SpecInvalidError(
                "修订必须说明评审反馈",
                {"field": "feedback"},
                code="REVISION_FEEDBACK_REQUIRED",
                http_status=400,
            )
        note = f"R{session.revision_no:02d} ({operator}): {str(feedback).strip()}"
        return replace(
            session,
            revision_no=session.revision_no + 1,
            status="DRAFT",
            approval=None,
            prd=None,
            change_notes=(*session.change_notes, note),
        )

    def approve_prd(
        self,
        session: RequirementSession,
        *,
        operator: str,
        comment: str = "",
    ) -> RequirementSession:
        """人工批准后冻结 PRD；没有独立评审通过记录时不得冻结。"""
        if not str(operator).strip():
            raise SpecInvalidError(
                "PRD 批准必须记录操作者",
                {"field": "operator"},
                code="APPROVER_REQUIRED",
                http_status=400,
            )
        if session.status != "REVIEW_APPROVED":
            raise SpecInvalidError(
                "独立评审未通过，不能批准并冻结 PRD",
                {"status": session.status},
                code="PRD_NOT_REVIEWED",
                http_status=409,
            )
        return replace(
            session,
            status="APPROVED",
            approval=HumanApproval(
                operator=str(operator).strip(),
                decision="APPROVED",
                comment=str(comment).strip(),
            ),
            prd=self.freeze_prd(session),
        )

    def freeze_prd(self, session: RequirementSession) -> PrdPackage:
        """把讨论结果冻结为 PRD，编号与来源均保留。"""
        target_users: tuple[str, ...] = ()
        scope: tuple[str, ...] = ()
        priorities: tuple[str, ...] = ()
        questions: tuple[str, ...] = ()
        acceptance: tuple[str, ...] = ()
        for proposal in session.proposals:
            target_users += proposal.target_users
            scope += proposal.scope
            priorities += proposal.priorities
            questions += proposal.open_questions
            if proposal.role == "tester":
                acceptance += proposal.scope
        for disagreement in session.disagreements:
            scope += (disagreement.resolution,)
        source_refs = tuple(
            [f"idea:{session.idea[:40]}"]
            + [f"proposal:{item.role}" for item in session.proposals]
            + [item.critique_id for item in session.critiques]
        )
        user = target_users[0] if target_users else "目标用户"
        first_scope = scope[0] if scope else session.idea
        requirements = (
            PrdRequirement(
                requirement_id="REQ-001",
                title=f"面向{user}的核心场景",
                description=session.idea,
                acceptance_ids=("AC-REQ-001-01",),
                priority=10,
                source_refs=("idea", "proposal:pm"),
            ),
            PrdRequirement(
                requirement_id="REQ-002",
                title=f"{first_scope}能力",
                description="覆盖已确认的核心功能范围和优先级。",
                acceptance_ids=("AC-REQ-002-01", "AC-REQ-002-02"),
                priority=20,
                source_refs=("proposal:pm", "proposal:architect"),
            ),
            PrdRequirement(
                requirement_id="REQ-003",
                title="可验证验收与证据追溯",
                description="每条验收条件均可回查任务、测试和首次失败证据。",
                acceptance_ids=("AC-REQ-003-01",),
                priority=30,
                source_refs=("proposal:tester",),
            ),
            PrdRequirement(
                requirement_id="REQ-004",
                title="人工确认与待澄清问题",
                description="人工批准后冻结基线，保留待澄清问题与修订记录。",
                acceptance_ids=("AC-REQ-004-01",),
                priority=40,
                source_refs=(
                    "proposal:ux",
                    *(item.disagreement_id for item in session.disagreements[:2]),
                ),
            ),
        )
        prd_id = str(session.context.get("prd_id") or "PRD-001").strip()
        return PrdPackage(
            prd_id=prd_id,
            version=f"{session.revision_no}.0",
            title=session.idea,
            target_users=_dedupe(target_users),
            scope=_dedupe(scope),
            priorities=_dedupe(priorities),
            open_questions=_dedupe(questions),
            acceptance_criteria=_dedupe(acceptance),
            requirements=requirements,
            source_refs=_dedupe(source_refs),
            change_notes=session.change_notes,
        )
