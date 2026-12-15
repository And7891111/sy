"""Architecture review, revision, confirmation, and PM handoff service."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from typing import Mapping

from orchestrator.architecture.agent import ArchitectureAgent
from orchestrator.architecture.models import (
    ArchitectureAuditEntry,
    ArchitectureDecision,
    ConfirmedPrd,
    DesignHandoff,
    DesignReview,
    DesignSpec,
    DesignStatus,
)
from orchestrator.core.errors import OrchestratorError


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _error(
    code: str,
    message: str,
    details: dict[str, object] | None = None,
    *,
    status: int = 409,
) -> OrchestratorError:
    return OrchestratorError(
        message,
        details,
        code=code,
        http_status=status,
    )


class ArchitectureDesignService:
    """Own the immutable Design Spec lifecycle and audit trail."""

    def __init__(self, agent: ArchitectureAgent | None = None) -> None:
        self.agent = agent or ArchitectureAgent()
        self._designs: dict[str, DesignSpec] = {}
        self._prds: dict[str, ConfirmedPrd] = {}
        self._history: dict[str, list[DesignSpec]] = {}
        self._reviews: dict[str, list[DesignReview]] = {}
        self._handoffs: dict[str, DesignHandoff] = {}
        self._audit: list[ArchitectureAuditEntry] = []

    @property
    def audit_trail(self) -> tuple[ArchitectureAuditEntry, ...]:
        return tuple(self._audit)

    def create_draft(
        self,
        prd: ConfirmedPrd,
        *,
        acceptance_overrides: Mapping[str, tuple[str, ...] | None] | None = None,
        operator: str = "architect-p1",
    ) -> DesignSpec:
        self._validate_prd(prd)
        design_id = f"DS-{prd.prd_id}"
        if design_id in self._designs:
            raise _error(
                "DESIGN_ALREADY_EXISTS",
                "Design Spec 已存在，请使用 revise 生成新修订",
                {"design_id": design_id},
            )
        design = self.agent.create_design(
            prd,
            acceptance_overrides=acceptance_overrides,
        )
        self._validate_design(prd, design)
        self._store(design)
        self._prds[design.design_id] = prd
        self._audit_event("CREATE_DRAFT", operator, "SUCCESS", design)
        return design

    def submit_for_review(
        self,
        design_id: str,
        *,
        operator: str = "architect-p1",
    ) -> DesignSpec:
        design = self.get(design_id)
        self._require_status(design, {DesignStatus.DRAFT})
        updated = replace(design, status=DesignStatus.REVIEW)
        self._store(updated)
        self._audit_event("SUBMIT_REVIEW", operator, "SUCCESS", updated)
        return updated

    def review(
        self,
        design_id: str,
        *,
        decision: ArchitectureDecision,
        reviewer_id: str,
        comment: str = "",
    ) -> DesignSpec:
        design = self.get(design_id)
        self._require_status(design, {DesignStatus.REVIEW})
        if not reviewer_id.strip():
            raise _error(
                "REVIEWER_REQUIRED",
                "设计评审必须记录 reviewer_id",
                {"design_id": design_id},
                status=400,
            )
        review = DesignReview(
            review_id=f"DR-{design.design_id}-R{design.revision_no}",
            design_id=design.design_id,
            revision_no=design.revision_no,
            reviewer_id=reviewer_id,
            decision=decision,
            comment=comment,
            created_at=_now(),
        )
        self._reviews.setdefault(design_id, []).append(review)
        next_status = (
            DesignStatus.REVIEW_APPROVED
            if decision is ArchitectureDecision.APPROVE
            else DesignStatus.CHANGES_REQUESTED
        )
        updated = replace(design, status=next_status)
        self._store(updated)
        self._audit_event(
            "REVIEW",
            reviewer_id,
            decision.value,
            updated,
            {"comment": comment},
        )
        return updated

    def revise(
        self,
        design_id: str,
        *,
        feedback: str,
        operator: str = "architect-p1",
        acceptance_overrides: Mapping[str, tuple[str, ...] | None] | None = None,
    ) -> DesignSpec:
        current = self.get(design_id)
        self._require_status(current, {DesignStatus.CHANGES_REQUESTED})
        prd = self._prds[current.design_id]
        revised = self.agent.create_design(
            prd,
            revision_no=current.revision_no + 1,
            change_notes=(*current.change_notes, f"评审反馈：{feedback}"),
            acceptance_overrides=acceptance_overrides,
        )
        self._validate_design(prd, revised)
        self._store(revised)
        self._audit_event(
            "REVISE",
            operator,
            "SUCCESS",
            revised,
            {"feedback": feedback},
        )
        return revised

    def confirm(
        self,
        design_id: str,
        *,
        operator: str,
        comment: str = "",
    ) -> DesignSpec:
        design = self.get(design_id)
        self._require_status(design, {DesignStatus.REVIEW_APPROVED})
        confirmed = replace(design, status=DesignStatus.CONFIRMED)
        self._store(confirmed)
        self._audit_event(
            "CONFIRM",
            operator,
            "SUCCESS",
            confirmed,
            {"comment": comment},
        )
        return confirmed

    def handoff(
        self,
        design_id: str,
        *,
        operator: str = "architect-p1",
    ) -> DesignHandoff:
        design = self.get(design_id)
        if design.status is not DesignStatus.CONFIRMED:
            raise _error(
                "DESIGN_NOT_CONFIRMED",
                "Design Spec 尚未确认，不能交给 P2",
                {
                    "design_id": design_id,
                    "status": design.status.value,
                },
            )
        handoff_id = f"HO-{design.design_id}-R{design.revision_no}"
        handoff = DesignHandoff(
            handoff_id=handoff_id,
            design_id=design.design_id,
            design_version=design.version,
            prd_id=design.prd_id,
            prd_version=design.prd_version,
            requirement_ids=tuple(
                dict.fromkeys(
                    item.requirement_id for item in design.acceptance_mappings
                )
            ),
            acceptance_mappings=design.acceptance_mappings,
            sent_at=_now(),
        )
        self._handoffs[handoff_id] = handoff
        self._audit_event("HANDOFF", operator, "SENT", design)
        return handoff

    def acknowledge(
        self,
        handoff_id: str,
        *,
        pm_owner: str,
        comment: str = "",
    ) -> DesignHandoff:
        handoff = self._handoffs.get(handoff_id)
        if handoff is None:
            raise _error(
                "HANDOFF_NOT_FOUND",
                "找不到设计交接记录",
                {"handoff_id": handoff_id},
                status=404,
            )
        if handoff.acknowledged:
            raise _error(
                "HANDOFF_ALREADY_ACKNOWLEDGED",
                "设计交接已经签收",
                {"handoff_id": handoff_id},
            )
        if not pm_owner.strip():
            raise _error(
                "PM_OWNER_REQUIRED",
                "PM 签收必须记录操作者",
                {"handoff_id": handoff_id},
                status=400,
            )
        updated = replace(
            handoff,
            acknowledged_at=_now(),
            acknowledged_by=pm_owner,
            acknowledgement_comment=comment,
        )
        self._handoffs[handoff_id] = updated
        design = self.get(updated.design_id)
        self._audit_event(
            "ACKNOWLEDGE_HANDOFF",
            pm_owner,
            "SUCCESS",
            design,
            {"handoff_id": handoff_id, "comment": comment},
        )
        return updated

    def get(self, design_id: str) -> DesignSpec:
        design = self._designs.get(design_id)
        if design is None:
            raise _error(
                "DESIGN_NOT_FOUND",
                "找不到 Design Spec",
                {"design_id": design_id},
                status=404,
            )
        return design

    def history(self, design_id: str) -> tuple[DesignSpec, ...]:
        return tuple(self._history.get(design_id, ()))

    def reviews(self, design_id: str) -> tuple[DesignReview, ...]:
        return tuple(self._reviews.get(design_id, ()))

    def get_handoff(self, handoff_id: str) -> DesignHandoff:
        handoff = self._handoffs.get(handoff_id)
        if handoff is None:
            raise _error(
                "HANDOFF_NOT_FOUND",
                "找不到设计交接记录",
                {"handoff_id": handoff_id},
                status=404,
            )
        return handoff

    def _store(self, design: DesignSpec) -> None:
        self._designs[design.design_id] = design
        self._history.setdefault(design.design_id, []).append(design)

    def _validate_prd(self, prd: ConfirmedPrd) -> None:
        if not prd.prd_id.strip() or not prd.version.strip():
            raise _error(
                "PRD_INVALID",
                "PRD 编号和版本不能为空",
                status=400,
            )
        requirement_ids = [item.requirement_id for item in prd.requirements]
        acceptance_ids = [
            acceptance_id
            for item in prd.requirements
            for acceptance_id in item.acceptance_ids
        ]
        if (
            not requirement_ids
            or len(set(requirement_ids)) != len(requirement_ids)
            or len(set(acceptance_ids)) != len(acceptance_ids)
        ):
            raise _error(
                "PRD_INVALID",
                "PRD 必须包含唯一的需求编号和验收编号",
                status=400,
            )

    def _validate_design(self, prd: ConfirmedPrd, design: DesignSpec) -> None:
        expected_requirements = {
            item.requirement_id for item in prd.requirements
        }
        expected_acceptance = {
            acceptance_id
            for item in prd.requirements
            for acceptance_id in item.acceptance_ids
        }
        actual_requirements = {
            item.requirement_id for item in design.acceptance_mappings
        }
        actual_acceptance = {
            item.acceptance_id for item in design.acceptance_mappings
        }
        module_ids = {item.module_id for item in design.modules}
        interface_ids = {item.interface_id for item in design.interfaces}
        detail: dict[str, object] = {}
        if expected_requirements - actual_requirements:
            detail["missing_requirement_ids"] = sorted(
                expected_requirements - actual_requirements
            )
        if expected_acceptance - actual_acceptance:
            detail["missing_acceptance_ids"] = sorted(
                expected_acceptance - actual_acceptance
            )
        if actual_requirements - expected_requirements:
            detail["unknown_requirement_ids"] = sorted(
                actual_requirements - expected_requirements
            )
        if actual_acceptance - expected_acceptance:
            detail["unknown_acceptance_ids"] = sorted(
                actual_acceptance - expected_acceptance
            )
        if self._duplicates(
            [item.acceptance_id for item in design.acceptance_mappings]
        ):
            detail["duplicate_acceptance_mappings"] = True
        if self._duplicates(
            [
                (item.requirement_id, item.acceptance_id)
                for item in design.acceptance_mappings
            ]
        ):
            detail["duplicate_requirement_acceptance_pairs"] = True
        if any(not module.file_scope for module in design.modules):
            detail["modules_without_file_scope"] = [
                module.module_id
                for module in design.modules
                if not module.file_scope
            ]
        if any(not interface.contract for interface in design.interfaces):
            detail["interfaces_without_contract"] = [
                interface.interface_id
                for interface in design.interfaces
                if not interface.contract
            ]
        if any(
            set(mapping.module_ids) - module_ids
            or set(mapping.interface_ids) - interface_ids
            for mapping in design.acceptance_mappings
        ):
            detail["unresolved_design_references"] = True
        if detail:
            raise _error(
                "DESIGN_TRACE_INVALID",
                "Design Spec 未完整保留 PRD 需求与验收编号",
                {"design_id": design.design_id, **detail},
                status=422,
            )

    @staticmethod
    def _duplicates(values: list[object]) -> bool:
        return len(set(values)) != len(values)

    @staticmethod
    def _require_status(
        design: DesignSpec,
        allowed: set[DesignStatus],
    ) -> None:
        if design.status not in allowed:
            raise _error(
                "DESIGN_STATUS_INVALID",
                "Design Spec 当前状态不允许该操作",
                {
                    "design_id": design.design_id,
                    "status": design.status.value,
                    "allowed": sorted(item.value for item in allowed),
                },
            )

    def _audit_event(
        self,
        action: str,
        operator: str,
        result: str,
        design: DesignSpec,
        details: dict[str, str] | None = None,
    ) -> None:
        self._audit.append(
            ArchitectureAuditEntry(
                action=action,
                operator=operator,
                result=result,
                created_at=_now(),
                design_id=design.design_id,
                design_version=design.version,
                details=dict(details or {}),
            )
        )
