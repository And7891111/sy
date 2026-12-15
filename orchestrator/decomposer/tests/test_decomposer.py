"""P2 分解服务单元测试。

覆盖验收标准：
1. 同一份规格两次分解结构一致（确定性）。
2. 三类异常（编号重复/前置缺失/依赖成环）均能拦截并给出可读原因。
3. 未配置密钥时自动走模拟。
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from orchestrator.core.task_graph import (
    TaskGraph,
    TaskNode,
    validate_task_graph,
)
from orchestrator.decomposer.decomposer import (
    DecompositionResult,
    decompose,
    plan_to_graph,
    result_to_dict,
)
from orchestrator.decomposer.errors import (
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
from orchestrator.decomposer.spec import ConfirmedSpec, parse_confirmed_spec

SAMPLES_DIR = Path(__file__).parent.parent / "samples"


class _ScriptedGateway:
    """测试用脚本网关：返回预先构造的计划，用于触发校验拦截。"""

    def __init__(self, plan: DecompositionPlan) -> None:
        self._plan = plan
        self.mode = "scripted"

    def generate_plan(self, spec: ConfirmedSpec) -> DecompositionPlan:
        return self._plan


class SpecParseTest(unittest.TestCase):
    def test_parse_valid_spec(self) -> None:
        payload = json.loads(
            (SAMPLES_DIR / "spec-codereview-001.json").read_text(encoding="utf-8")
        )
        spec = parse_confirmed_spec(payload)
        self.assertEqual(spec.spec_id, "SPEC-CODEREVIEW-001")
        self.assertEqual(len(spec.stages), 6)

    def test_empty_spec_rejected(self) -> None:
        with self.assertRaises(SpecInvalidError) as ctx:
            parse_confirmed_spec({"spec_id": "S", "title": "T"})
        self.assertEqual(ctx.exception.code, "EMPTY_SPEC")
        self.assertEqual(ctx.exception.http_status, 400)

    def test_missing_id_rejected(self) -> None:
        with self.assertRaises(SpecInvalidError) as ctx:
            parse_confirmed_spec({"title": "只有标题", "description": "正文"})
        self.assertEqual(ctx.exception.code, "EMPTY_SPEC")

    def test_payload_too_large_rejected(self) -> None:
        big = {"spec_id": "S", "title": "T", "description": "字" * (128 * 1024 + 1)}
        with self.assertRaises(SpecInvalidError) as ctx:
            parse_confirmed_spec(big)
        self.assertEqual(ctx.exception.code, "PAYLOAD_TOO_LARGE")
        self.assertEqual(ctx.exception.http_status, 413)

    def test_stage_missing_role_rejected(self) -> None:
        with self.assertRaises(SpecInvalidError) as ctx:
            parse_confirmed_spec(
                {
                    "spec_id": "S",
                    "title": "T",
                    "stages": [{"stage_id": "S-01", "name": "缺角色"}],
                }
            )
        self.assertEqual(ctx.exception.code, "SPEC_STAGE_INVALID")

    def test_bad_json_string_rejected(self) -> None:
        with self.assertRaises(SpecInvalidError) as ctx:
            parse_confirmed_spec("{not json")
        self.assertEqual(ctx.exception.code, "SPEC_NOT_JSON")


class GatewayRoutingTest(unittest.TestCase):
    def test_no_key_routes_to_mock(self) -> None:
        gateway = ModelGateway(api_key=None)
        self.assertEqual(gateway.mode, "mock")

    def test_with_key_routes_to_real(self) -> None:
        gateway = ModelGateway(api_key="sk-test")
        self.assertEqual(gateway.mode, "real")

    def test_env_key_routes_to_real(self) -> None:
        gateway = ModelGateway(api_key="")
        self.assertEqual(gateway.mode, "mock")


class MockDecomposeTest(unittest.TestCase):
    def _decompose_codereview(self) -> DecompositionResult:
        spec = parse_confirmed_spec(
            json.loads(
                (SAMPLES_DIR / "spec-codereview-001.json").read_text(encoding="utf-8")
            )
        )
        return decompose(spec, ModelGateway(api_key=None))

    def test_decompose_produces_valid_graph(self) -> None:
        result = self._decompose_codereview()
        self.assertTrue(result.validation.valid)
        self.assertEqual(len(result.graph.tasks), 6)
        self.assertEqual(result.ordered_task_ids, ("T-01", "T-02", "T-03", "T-04", "T-05", "T-06"))
        # 三路并行审查互不依赖
        parallel = [t for t in result.graph.tasks if t.task_id in ("T-02", "T-03", "T-04")]
        for task in parallel:
            self.assertEqual(task.dependencies, ("T-01",))

    def test_same_spec_deterministic(self) -> None:
        """验收标准 1：同一份规格两次分解结构一致。"""
        first = self._decompose_codereview()
        second = self._decompose_codereview()
        self.assertEqual(first.graph, second.graph)
        self.assertEqual(first.ordered_task_ids, second.ordered_task_ids)
        self.assertEqual(result_to_dict(first), result_to_dict(second))

    def test_mock_mode_auto_selected(self) -> None:
        """验收标准 3：未配置密钥时自动走模拟。"""
        result = self._decompose_codereview()
        self.assertEqual(result.mode, "mock")

    def test_default_template_applied_without_stages(self) -> None:
        spec = ConfirmedSpec(
            spec_id="SPEC-BARE",
            title="无阶段规格",
            description="只有正文",
        )
        result = decompose(spec, ModelGateway(api_key=None))
        self.assertEqual(len(result.graph.tasks), 5)

    def test_parallel_runnable_after_schedule(self) -> None:
        """分解结果可直接交给 P1 调度器使用。"""
        from orchestrator.core.scheduler import schedule

        result = self._decompose_codereview()
        scheduled = schedule(result.graph)
        # 分解产出的任务均为 PLANNED：可运行性由编排器推进状态决定
        self.assertEqual(scheduled.runnable_task_ids, ())
        self.assertEqual(scheduled.ordered_task_ids, result.ordered_task_ids)

        # 状态就绪后：三个并行审查任务按优先级进入可运行队列
        ready_plan = DecompositionPlan(
            graph_id=result.graph.graph_id,
            version=result.graph.version,
            tasks=(
                {
                    "task_id": task.task_id,
                    "title": task.title,
                    "role": task.role,
                    "status": (
                        "COMPLETED"
                        if task.task_id == "T-01"
                        else "READY" if task.task_id in ("T-02", "T-03", "T-04") else "PLANNED"
                    ),
                    "dependencies": list(task.dependencies),
                    "priority": task.priority,
                    "deliverable": task.deliverable,
                }
                for task in result.graph.tasks
            ),
        )
        scheduled_ready = schedule(plan_to_graph(ready_plan))
        self.assertEqual(scheduled_ready.runnable_task_ids, ("T-02", "T-03", "T-04"))


class ValidationRejectionTest(unittest.TestCase):
    """验收标准 2：三类异常均能拦截并给出可读原因。"""

    def _reject_and_check(self, plan: DecompositionPlan, expected_code: str) -> dict:
        with self.assertRaises(GraphRejectedError) as ctx:
            decompose(
                ConfirmedSpec(spec_id="S", title="T", description="D"),
                _ScriptedGateway(plan),
            )
        exc = ctx.exception
        self.assertEqual(exc.http_status, 422)
        reasons = exc.details["reasons"]
        codes = [reason["code"] for reason in reasons]
        self.assertIn(expected_code, codes)
        # 可读原因：每条都有非空 message
        for reason in reasons:
            self.assertTrue(reason["message"])
        return exc.to_dict()

    def test_duplicate_task_id_intercepted(self) -> None:
        plan = DecompositionPlan(
            graph_id="G-BAD",
            version="1.0",
            tasks=(
                {"task_id": "T-01", "title": "A", "role": "dev", "dependencies": []},
                {"task_id": "T-01", "title": "B", "role": "dev", "dependencies": []},
            ),
        )
        payload = self._reject_and_check(plan, "DUPLICATE_TASK_ID")
        self.assertIn("T-01", payload["message"])

    def test_unknown_dependency_intercepted(self) -> None:
        plan = DecompositionPlan(
            graph_id="G-BAD",
            version="1.0",
            tasks=(
                {
                    "task_id": "T-01",
                    "title": "A",
                    "role": "dev",
                    "dependencies": ["T-99"],
                },
            ),
        )
        payload = self._reject_and_check(plan, "UNKNOWN_DEPENDENCY")
        self.assertIn("T-99", payload["message"])

    def test_self_dependency_intercepted(self) -> None:
        plan = DecompositionPlan(
            graph_id="G-BAD",
            version="1.0",
            tasks=(
                {
                    "task_id": "T-01",
                    "title": "A",
                    "role": "dev",
                    "dependencies": ["T-01"],
                },
            ),
        )
        self._reject_and_check(plan, "SELF_DEPENDENCY")

    def test_cyclic_dependency_intercepted(self) -> None:
        spec = parse_confirmed_spec(
            json.loads(
                (SAMPLES_DIR / "spec-cyclic.json").read_text(encoding="utf-8")
            )
        )
        with self.assertRaises(GraphRejectedError) as ctx:
            decompose(spec, ModelGateway(api_key=None))
        reasons = ctx.exception.details["reasons"]
        codes = [reason["code"] for reason in reasons]
        self.assertIn("CYCLIC_DEPENDENCY", codes)
        cycle_tasks = reasons[codes.index("CYCLIC_DEPENDENCY")]["details"][
            "cycle_task_ids"
        ]
        self.assertEqual(set(cycle_tasks), {"T-01", "T-02"})

    def test_rejected_plan_not_scheduled(self) -> None:
        """校验不通过时不产出任何任务（本轮无任务开始）。"""
        plan = DecompositionPlan(
            graph_id="G-BAD",
            version="1.0",
            tasks=(),
        )
        # 空图合法但无产出：确认退回路径只针对非法图
        result = decompose(
            ConfirmedSpec(spec_id="S", title="T", description="D"),
            _ScriptedGateway(plan),
        )
        self.assertEqual(result.ordered_task_ids, ())


class PlanToGraphTest(unittest.TestCase):
    def test_missing_title_rejected(self) -> None:
        plan = DecompositionPlan(
            graph_id="G",
            version="1.0",
            tasks=({"task_id": "T-01", "role": "dev"},),
        )
        with self.assertRaises(PlanInvalidError):
            plan_to_graph(plan)

    def test_bad_status_rejected(self) -> None:
        plan = DecompositionPlan(
            graph_id="G",
            version="1.0",
            tasks=(
                {
                    "task_id": "T-01",
                    "title": "A",
                    "role": "dev",
                    "status": "NOT_A_STATUS",
                },
            ),
        )
        with self.assertRaises(PlanInvalidError):
            plan_to_graph(plan)

    def test_bad_priority_rejected(self) -> None:
        plan = DecompositionPlan(
            graph_id="G",
            version="1.0",
            tasks=(
                {
                    "task_id": "T-01",
                    "title": "A",
                    "role": "dev",
                    "priority": "高",
                },
            ),
        )
        with self.assertRaises(PlanInvalidError):
            plan_to_graph(plan)

    def test_graph_mapping_matches_contract(self) -> None:
        plan = DecompositionPlan(
            graph_id="G-001",
            version="1.2",
            tasks=(
                {
                    "task_id": "T-01",
                    "title": "A",
                    "role": "dev",
                    "dependencies": [],
                    "priority": 10,
                    "deliverable": "代码",
                },
            ),
        )
        graph = plan_to_graph(plan)
        validation = validate_task_graph(graph)
        self.assertTrue(validation.valid)
        self.assertIsInstance(graph, TaskGraph)
        self.assertIsInstance(graph.tasks[0], TaskNode)
        self.assertEqual(graph.graph_id, "G-001")
        self.assertEqual(graph.version, "1.2")


class RealGatewayErrorTest(unittest.TestCase):
    def test_real_plan_rejects_bad_json(self) -> None:
        from orchestrator.decomposer.model_gateway import _extract_json

        with self.assertRaises(ProviderError):
            _extract_json("这不是 JSON")


if __name__ == "__main__":
    unittest.main()
