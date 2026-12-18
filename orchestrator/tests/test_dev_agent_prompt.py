"""开发 Agent 提示词必须约束产物体积，避免长 JSON 被截断。"""
from types import SimpleNamespace

from orchestrator.sandbox.dev_agent import _implement_prompt


def test_implement_prompt_limits_output_size():
    task = SimpleNamespace(
        task_id="DEV-001",
        title="实现导出",
        dependencies=("QA-PRE",),
        role="developer",
        deliverable="源代码 / 实现产物",
    )
    prompt = _implement_prompt(
        task, "规格", "设计", "", ("TEST-001",), 1
    )
    assert "最多输出 3 个文件" in prompt
    assert "避免超长输出导致 JSON 截断" in prompt
