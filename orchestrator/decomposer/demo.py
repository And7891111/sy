"""P2 分解服务演示入口。

运行：python -m orchestrator.decomposer.demo
演示内容：样例规格 → 分解 → 三项校验通过 → 确定性（两次分解一致）→
无密钥自动走模拟。
"""

from __future__ import annotations

import json
from pathlib import Path

from orchestrator.decomposer.decomposer import decompose, result_to_dict
from orchestrator.decomposer.errors import DecomposerError
from orchestrator.decomposer.model_gateway import ModelGateway
from orchestrator.decomposer.requirement import PrdPackage, PrdRequirement
from orchestrator.decomposer.service import ProductWorkflowService
from orchestrator.decomposer.spec import parse_confirmed_spec

SAMPLES_DIR = Path(__file__).parent / "samples"


def _load(name: str) -> dict:
    return json.loads((SAMPLES_DIR / name).read_text(encoding="utf-8"))


def run_demo() -> dict:
    spec = parse_confirmed_spec(_load("spec-codereview-001.json"))
    gateway = ModelGateway()

    first = decompose(spec, gateway)
    second = decompose(spec, gateway)
    deterministic = first.graph == second.graph and first.ordered_task_ids == second.ordered_task_ids

    demo = {
        "gateway_mode": gateway.mode,
        "spec_id": spec.spec_id,
        "graph_id": first.graph.graph_id,
        "ordered_task_ids": list(first.ordered_task_ids),
        "deterministic": deterministic,
        "validation_valid": first.validation.valid,
        "tasks": result_to_dict(first)["tasks"],
    }
    print(json.dumps(demo, ensure_ascii=False, indent=2))
    return demo


def _prd_package_from_spec(spec):
    """把样例规格的需求基线包装成 PRD，用于演示 PM 规划。"""
    return PrdPackage(
        prd_id=spec.context.get("prd_id") or f"PRD-{spec.spec_id}",
        version=spec.context.get("prd_version") or "1.0",
        title=spec.title,
        target_users=("项目团队",),
        scope=tuple(item.title for item in spec.requirements),
        priorities=("按需求编号顺序实现",),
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


def run_assignment3_demo() -> dict:
    """演示作业3 P2 全链路：需求讨论 → PRD → WBS → 任务图。"""
    service = ProductWorkflowService(gateway=ModelGateway(api_key=None))
    result = service.run_from_idea(
        "为项目团队搭建在线需求讨论、规格确认与任务编排工作台",
        prd_id="PRD-P2-DEMO",
        operator="demo-user",
        context={"target_users": "项目团队"},
    )
    summary = {
        "session_status": result.session.status,
        "role_proposals": [item.role for item in result.session.proposals],
        "critiques": len(result.session.critiques),
        "disagreements": len(result.session.disagreements),
        "review_decisions": [
            item.decision.value for item in result.session.review_decisions
        ],
        "prd_version": result.session.prd.version if result.session.prd else None,
        "template_id": result.spec.template_id,
        "wbs_levels": sorted({node.level for node in result.planning.wbs}),
        "ordered_task_ids": list(
            result.planning.decomposition.ordered_task_ids
        ),
        "traceability_rows": len(result.planning.traceability),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def run_two_specs_demo() -> dict:
    """演示同一模板下，聊天与内容社区产生不同 WBS 与验收映射。"""
    service = ProductWorkflowService(gateway=ModelGateway(api_key=None))
    summaries: dict[str, dict] = {}
    for name in ("spec-chat-001.json", "spec-content-community-001.json"):
        spec = service.import_spec(SAMPLES_DIR / name)
        plan = service.plan(_prd_package_from_spec(spec), spec)
        summaries[spec.spec_id] = {
            "template_id": spec.template_id,
            "wbs_task_titles": [
                node.title for node in plan.wbs if node.level == 3
            ],
            "acceptance_ids": sorted(
                {
                    acceptance
                    for row in plan.traceability
                    for acceptance in row.acceptance_ids
                }
            ),
        }
    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    return summaries


def run_reject_demo() -> None:
    """演示三项校验拦截：依赖成环的规格样例。"""
    spec = parse_confirmed_spec(_load("spec-cyclic.json"))
    try:
        decompose(spec, ModelGateway())
    except DecomposerError as exc:
        print(json.dumps(exc.to_dict(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run_demo()
    print("--- 作业3 P2 全链路演示 ---")
    run_assignment3_demo()
    print("--- 同模板不同规格演示 ---")
    run_two_specs_demo()
    print("--- 校验拦截演示 ---")
    run_reject_demo()
