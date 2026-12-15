"""Immutable models for the P1 Design Spec lifecycle."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class DesignStatus(str, Enum):
    DRAFT = "DRAFT"
    REVIEW = "REVIEW"
    REVIEW_APPROVED = "REVIEW_APPROVED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"
    CONFIRMED = "CONFIRMED"


class ArchitectureDecision(str, Enum):
    APPROVE = "APPROVE"
    REQUEST_CHANGES = "REQUEST_CHANGES"


@dataclass(frozen=True)
class RequirementRef:
    """A requirement baseline entry and its acceptance identifiers."""

    requirement_id: str
    title: str
    acceptance_ids: tuple[str, ...]
    description: str = ""


@dataclass(frozen=True)
class ConfirmedPrd:
    """Confirmed PRD snapshot supplied by P2."""

    prd_id: str
    version: str
    title: str
    requirements: tuple[RequirementRef, ...]


@dataclass(frozen=True)
class DesignModule:
    module_id: str
    name: str
    responsibility: str
    file_scope: tuple[str, ...]
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class DesignInterface:
    interface_id: str
    name: str
    module_id: str
    contract: str
    depends_on: tuple[str, ...] = ()


@dataclass(frozen=True)
class AcceptanceMapping:
    requirement_id: str
    acceptance_id: str
    module_ids: tuple[str, ...]
    interface_ids: tuple[str, ...]
    evidence: str


@dataclass(frozen=True)
class DesignSpec:
    design_id: str
    prd_id: str
    prd_version: str
    revision_no: int
    version: str
    title: str
    status: DesignStatus
    modules: tuple[DesignModule, ...]
    interfaces: tuple[DesignInterface, ...]
    acceptance_mappings: tuple[AcceptanceMapping, ...]
    change_notes: tuple[str, ...] = ()
    created_at: str = ""


@dataclass(frozen=True)
class DesignReview:
    review_id: str
    design_id: str
    revision_no: int
    reviewer_id: str
    decision: ArchitectureDecision
    comment: str
    created_at: str


@dataclass(frozen=True)
class DesignHandoff:
    handoff_id: str
    design_id: str
    design_version: str
    prd_id: str
    prd_version: str
    requirement_ids: tuple[str, ...]
    acceptance_mappings: tuple[AcceptanceMapping, ...]
    sent_at: str
    acknowledged_at: str | None = None
    acknowledged_by: str | None = None
    acknowledgement_comment: str = ""

    @property
    def acknowledged(self) -> bool:
        return self.acknowledged_at is not None


@dataclass(frozen=True)
class ArchitectureAuditEntry:
    action: str
    operator: str
    result: str
    created_at: str
    design_id: str
    design_version: str
    details: dict[str, str] = field(default_factory=dict)
