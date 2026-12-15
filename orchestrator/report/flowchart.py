"""P5-09 Mermaid 流程图报告生成器。

复用 P1 冻结接口 ``TaskGraph.to_mermaid()`` 生成 Markdown 流程图文件。
P5 不在这里自行遍历任务图或生成依赖边，只负责包装 Markdown 围栏与落盘。
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Union

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型检查
    from orchestrator.core.task_graph import TaskGraph

DEFAULT_FLOWCHART_PATH = Path("artifacts/reports/flowchart.md")
PathLike = Union[str, Path]


def build_mermaid_markdown(mermaid_source: str) -> str:
    """把原始 Mermaid 源码包装成 Markdown 代码围栏。"""
    if mermaid_source is None:
        raise ValueError("Mermaid 源码不能为空")
    source = str(mermaid_source)
    if not source.strip():
        raise ValueError("Mermaid 源码不能为空")
    if not source.endswith("\n"):
        source += "\n"
    return "# Task DAG\n\n```mermaid\n" + source + "```\n"


def write_mermaid_flowchart(
    graph: "TaskGraph",
    output_path: PathLike = DEFAULT_FLOWCHART_PATH,
) -> Path:
    """调用 P1 的 ``to_mermaid()``，生成并写入 Markdown 流程图文件。"""
    if graph is None:
        raise ValueError("缺少 TaskGraph：无法生成 Mermaid 流程图")

    mermaid_source = graph.to_mermaid()
    markdown = build_mermaid_markdown(mermaid_source)

    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(markdown, encoding="utf-8")
    return target
