"""End-to-end P1 Assignment 3 demonstration.

The demo connects the P1 Architecture Agent to P2 decomposition, P3 artifact
review, immutable run version binding, and the P1 execution controller.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

from orchestrator.architecture.models import (
    ArchitectureDecision,
    ConfirmedPrd,
    RequirementRef,
)
from orchestrator.architecture.service import ArchitectureDesignService
from orchestrator.core.errors import TaskGraphInvalidError
from orchestrator.core.events import EventJournal
from orchestrator.core.execution_control import (
    ExecutionController,
    ExecutionTerminal,
)
from orchestrator.core.run_records import RunRecorder
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus
from orchestrator.core.versioning import RunVersionStore
from orchestrator.decomposer.decomposer import decompose
from orchestrator.decomposer.model_gateway import ModelGateway
from orchestrator.decomposer.spec import ConfirmedSpec, SpecStage
from orchestrator.quality.gate import PlannedTask
from orchestrator.quality.review import ArtifactEvidence, review_artifact


def _demo_prd() -> ConfirmedPrd:
    return ConfirmedPrd(
        prd_id="PRD-CODE-REVIEW",
        version="1.0",
        title="代码审查工作流",
        requirements=(
            RequirementRef(
                requirement_id="REQ-PARSE",
                title="解析提交差异",
                acceptance_ids=("AC-PARSE-01",),
                description="读取 Diff、项目约定和提交元数据。",
            ),
            RequirementRef(
                requirement_id="REQ-REVIEW",
                title="独立多视角评审",
                acceptance_ids=("AC-REVIEW-01", "AC-REVIEW-02"),
                description="对规范、逻辑与安全风险给出可追溯结论。",
            ),
            RequirementRef(
                requirement_id="REQ-DECIDE",
                title="形成合并结论",
                acceptance_ids=("AC-DECIDE-01",),
                description="聚合证据并给出放行、退回或人工复核结论。",
            ),
        ),
    )


def _design_to_confirmed_spec(design, prd: ConfirmedPrd) -> ConfirmedSpec:
    """Map P1 Design Spec modules to a P2 input without losing trace IDs."""
    module_stages: list[SpecStage] = []
    previous = []
    for index, module in enumerate(design.modules, start=1):
        stage_id = f"S-MOD-{index:02d}"
        module_stages.append(
            SpecStage(
                stage_id=stage_id,
                name=module.name,
                role="developer",
                deliverable=f"{module.module_id} implementation",
                depends_on=(),
                priority=50,
            )
        )
        previous.append(stage_id)

    review_stage = SpecStage(
        stage_id="S-REVIEW",
        name="独立设计评审",
        role="reviewer",
        deliverable="设计评审结论",
        depends_on=tuple(previous),
        priority=40,
    )
    integration_stage = SpecStage(
        stage_id="S-INTEGRATE",
        name="集成与质量门禁",
        role="quality-gate",
        deliverable="门禁结论与证据",
        depends_on=(review_stage.stage_id,),
        priority=60,
    )
    requirement_map = {
        mapping.requirement_id: mapping.acceptance_id
        for mapping in design.acceptance_mappings
    }
    return ConfirmedSpec(
        spec_id=design.design_id,
        title=prd.title,
        description=(
            f"Design Spec {design.version}; "
            "由 P1 架构 Agent 产出并已由 P2 PM 签收。"
        ),
        stages=(*module_stages, review_stage, integration_stage),
        context={
            "design_version": design.version,
            "prd_id": prd.prd_id,
            "prd_version": prd.version,
            "requirement_to_acceptance": json.dumps(
                requirement_map,
                ensure_ascii=False,
                sort_keys=True,
            ),
        },
    )


def run_assignment3_demo() -> dict[str, Any]:
    prd = _demo_prd()
    architecture = ArchitectureDesignService()
    design = architecture.create_draft(prd)
    architecture.submit_for_review(design.design_id)
    architecture.review(
        design.design_id,
        decision=ArchitectureDecision.APPROVE,
        reviewer_id="independent-architect",
        comment="模块、接口、文件和验收映射完整。",
    )
    confirmed_design = architecture.confirm(
        design.design_id,
        operator="architect-p1",
        comment="冻结设计基线",
    )
    handoff = architecture.handoff(confirmed_design.design_id)
    handoff = architecture.acknowledge(
        handoff.handoff_id,
        pm_owner="pm-p2",
        comment="P2 已签收，可生成 WBS。",
    )

    p2_spec = _design_to_confirmed_spec(confirmed_design, prd)
    decomposition = decompose(p2_spec, ModelGateway(api_key=None))
    graph = decomposition.graph

    version_store = RunVersionStore()
    snapshot = version_store.capture(
        run_id="R-A3-DEMO",
        template={
            "template_id": "TPL-SE-WORKFLOW",
            "version": "3.0",
        },
        design_spec={
            "spec_id": confirmed_design.design_id,
            "version": confirmed_design.version,
            "module_ids": [module.module_id for module in confirmed_design.modules],
        },
        graph=graph,
    )

    journal = EventJournal()
    recorder = RunRecorder(journal)
    planned = {
        task.task_id: PlannedTask(
            criteria=(task.deliverable,),
            requirement_ids=tuple(item.requirement_id for item in prd.requirements),
            test_ids=(f"TEST-{task.task_id}",),
        )
        for task in graph.tasks
    }
    evidence: dict[str, ArtifactEvidence] = {}
    gate_decisions: dict[str, str] = {}

    def execute(task: TaskNode) -> TaskNode:
        artifact = f"artifacts/p1-assignment3/{task.task_id}.md"
        task_plan = planned[task.task_id]
        evidence[task.task_id] = ArtifactEvidence(
            artifact_paths=(artifact,),
            criterion_results={item: True for item in task_plan.criteria},
            test_results={item: True for item in task_plan.test_ids},
        )
        return replace(task, status=TaskStatus.REVIEW)

    def review(task: TaskNode) -> TaskNode:
        result = review_artifact(
            task,
            planned[task.task_id],
            evidence[task.task_id],
        )
        gate_decisions[task.task_id] = result.assessment.decision
        return result.task

    controller = ExecutionController(
        run_id="R-A3-DEMO",
        graph=graph,
        execute=execute,
        review=review,
        journal=journal,
        recorder=recorder,
        record_attempts=True,
        snapshot=snapshot,
        max_rework_per_task=2,
    )
    controller.start()
    controller.pause(operator="demo-operator", reason="演示暂停后不派发新节点")
    paused = controller.advance()
    controller.resume(operator="demo-operator")
    result = controller.run()

    if result.terminal is not ExecutionTerminal.COMPLETED:
        raise RuntimeError(f"P1 作业3演示未完成：{result.terminal.value}")

    original_dependency = version_store.open_graph("R-A3-DEMO").by_id["T-05"].dependencies
    edited_graph = replace(
        graph,
        version="3.1-draft",
        tasks=tuple(
            replace(task, dependencies=("T-MISSING",))
            if task.task_id == "T-05"
            else task
            for task in graph.tasks
        ),
    )
    invalid_graph_blocked = False
    try:
        version_store.trial_run(edited_graph)
    except TaskGraphInvalidError:
        invalid_graph_blocked = True

    run = recorder.get_run("R-A3-DEMO")
    for node_run in run.node_runs:
        version_store.bind_artifact(
            "R-A3-DEMO",
            node_id=node_run.node_id,
            attempt_no=node_run.attempt_no,
            reference=f"artifacts/p1-assignment3/{node_run.node_id}.md",
        )
    events = journal.list_for_run("R-A3-DEMO")
    summary: dict[str, Any] = {
        "prd": {"prd_id": prd.prd_id, "version": prd.version},
        "design_spec": {
            "design_id": confirmed_design.design_id,
            "version": confirmed_design.version,
            "status": confirmed_design.status.value,
            "handoff_acknowledged_by": handoff.acknowledged_by,
            "requirement_ids": list(handoff.requirement_ids),
            "acceptance_ids": [
                item.acceptance_id for item in handoff.acceptance_mappings
            ],
        },
        "run_id": snapshot.run_id,
        "versions": {
            "template": f"{snapshot.template_id}@{snapshot.template_version}",
            "spec": f"{snapshot.spec_id}@{snapshot.spec_version}",
            "graph": f"{snapshot.graph_id}@{snapshot.graph_version}",
        },
        "scheduler": {
            "ordered_task_ids": list(decomposition.ordered_task_ids),
            "mode": decomposition.mode,
        },
        "paused_dispatch_count": len(paused.dispatched_task_ids),
        "terminal": result.terminal.value,
        "gate_decisions": gate_decisions,
        "node_attempts": len(run.node_runs),
        "artifact_references": len(
            version_store.list_artifacts("R-A3-DEMO")
        ),
        "event_count": len(events),
        "old_run_dependency": list(original_dependency),
        "invalid_dependency_blocked": invalid_graph_blocked,
        "architecture_audit_events": len(architecture.audit_trail),
        "control_events": [
            event.event_type.value
            for event in events
            if event.operator is not None
        ],
    }

    report_path = Path("artifacts/reports/p1-assignment3-summary.md")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        "# P1 Assignment 3 integration evidence\n\n"
        "```json\n"
        + json.dumps(summary, ensure_ascii=False, indent=2)
        + "\n```\n",
        encoding="utf-8",
    )
    summary["report_path"] = str(report_path)
    return summary


if __name__ == "__main__":
    print(json.dumps(run_assignment3_demo(), ensure_ascii=False, indent=2))
