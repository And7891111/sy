import pytest

from orchestrator.architecture.models import (
    ArchitectureDecision,
    ConfirmedPrd,
    RequirementRef,
)
from orchestrator.architecture.service import ArchitectureDesignService
from orchestrator.core.errors import OrchestratorError


def confirmed_prd():
    return ConfirmedPrd(
        prd_id="PRD-001",
        version="1.0",
        title="代码审查工作台",
        requirements=(
            RequirementRef(
                requirement_id="REQ-001",
                title="提交审查任务",
                acceptance_ids=("AC-001-A", "AC-001-B"),
            ),
            RequirementRef(
                requirement_id="REQ-002",
                title="查看审查结果",
                acceptance_ids=("AC-002-A",),
            ),
        ),
    )


def test_design_spec_preserves_every_requirement_and_acceptance_id():
    service = ArchitectureDesignService()
    design = service.create_draft(confirmed_prd())

    mapped_requirements = {item.requirement_id for item in design.acceptance_mappings}
    mapped_acceptance = {item.acceptance_id for item in design.acceptance_mappings}

    assert mapped_requirements == {"REQ-001", "REQ-002"}
    assert mapped_acceptance == {"AC-001-A", "AC-001-B", "AC-002-A"}
    assert all(module.file_scope for module in design.modules)
    assert all(interface.contract for interface in design.interfaces)


def test_design_must_be_confirmed_before_pm_handoff_and_ack_is_recorded():
    service = ArchitectureDesignService()
    design = service.create_draft(confirmed_prd())
    reviewed = service.submit_for_review(design.design_id)
    approved = service.review(
        reviewed.design_id,
        decision=ArchitectureDecision.APPROVE,
        reviewer_id="reviewer-1",
        comment="接口和文件范围可执行",
    )
    confirmed = service.confirm(
        approved.design_id,
        operator="architect-p1",
        comment="确认冻结设计基线",
    )
    handoff = service.handoff(confirmed.design_id)
    acknowledged = service.acknowledge(
        handoff.handoff_id,
        pm_owner="pm-p2",
        comment="已接收并用于 WBS 分解",
    )

    assert confirmed.status.value == "CONFIRMED"
    assert handoff.design_version == confirmed.version
    assert acknowledged.acknowledged_by == "pm-p2"
    assert acknowledged.acknowledged_at is not None
    assert set(acknowledged.requirement_ids) == {"REQ-001", "REQ-002"}


def test_design_cannot_be_handed_off_before_confirmation():
    service = ArchitectureDesignService()
    design = service.create_draft(confirmed_prd())

    with pytest.raises(OrchestratorError) as error:
        service.handoff(design.design_id)

    assert error.value.code == "DESIGN_NOT_CONFIRMED"


def test_revision_preserves_requirement_traceability_and_increments_version():
    service = ArchitectureDesignService()
    design = service.create_draft(confirmed_prd())
    service.submit_for_review(design.design_id)
    changed = service.review(
        design.design_id,
        decision=ArchitectureDecision.REQUEST_CHANGES,
        reviewer_id="reviewer-1",
        comment="补充数据存储模块",
    )
    revised = service.revise(
        changed.design_id,
        feedback="增加持久化边界",
        operator="architect-p1",
    )

    assert revised.revision_no == 2
    assert revised.version.startswith("1.0-r2")
    assert {item.requirement_id for item in revised.acceptance_mappings} == {
        "REQ-001",
        "REQ-002",
    }
    assert any("持久化边界" in note for note in revised.change_notes)


def test_missing_acceptance_mapping_is_rejected():
    service = ArchitectureDesignService()

    with pytest.raises(OrchestratorError) as error:
        service.create_draft(
            confirmed_prd(),
            acceptance_overrides={"AC-002-A": None},
        )

    assert error.value.code == "DESIGN_TRACE_INVALID"
