"""P4 任务处理器（handler）。

执行器（executor.py）只管流程；"任务内容怎么生成"由 handler 决定。
第一步先用 LocalTemplateHandler：不接大模型，直接在 artifacts/ 下产出真实
文件，让 demo 不再是 "simulated" 占位。
后续完成任务 C（真实产物生成）时，新增 LLMHandler 调用模型生成内容——
实现同样的 execute(task, attempt_no) 签名即可替换，执行器无需改动。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from orchestrator.core.task_graph import TaskNode

TEMPLATE_BODY = (
    "# {title}\n\n"
    "- task_id: {task_id}\n"
    "- role: {role}\n"
    "- attempt: {attempt_no}\n\n"
    "P4 第一步：本地模板产物。接入大模型后由 LLMHandler 生成真实内容。\n"
)


class LocalTemplateHandler:
    """本地模板处理器：按任务编号在 artifacts/ 下产出一份 Markdown 说明文件。

    写入是幂等的（同一路径覆盖写），因此失败重跑不会产生脏数据，
    符合 agent-policy 对"可安全重跑"的要求。
    """

    def __init__(self, base_dir: Path | str = "artifacts") -> None:
        self.base_dir = Path(base_dir)

    def execute(self, task: TaskNode, attempt_no: int) -> dict[str, Any]:
        task_dir = self.base_dir / "tasks" / task.task_id
        task_dir.mkdir(parents=True, exist_ok=True)
        artifact_path = task_dir / "artifact.md"
        artifact_path.write_text(
            TEMPLATE_BODY.format(
                title=task.title,
                task_id=task.task_id,
                role=task.role,
                attempt_no=attempt_no,
            ),
            encoding="utf-8",
        )
        return {
            "task_id": task.task_id,
            "artifact": str(artifact_path),
        }
