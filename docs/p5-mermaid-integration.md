# P5 Mermaid 流程图接入说明

## 1. 已冻结接口

`TaskGraph` 提供：

```python
def to_mermaid(self) -> str:
    """返回纯 Mermaid 源码，不包含 Markdown 围栏。"""
```

调用：

```python
from orchestrator.core.task_graph import TaskGraph

mermaid_source = graph.to_mermaid()
```

约束：

- 只返回 Mermaid 源码，不返回 Markdown 代码围栏；
- 默认方向为 `flowchart LR`；
- 节点 ID 按任务顺序固定为 `N0`、`N1`、`N2`；
- 节点标签包含任务编号、标题和当前状态；
- 依赖边以任务顺序稳定输出，同一依赖只输出一次；
- 文本中的引号、HTML 特殊字符和换行会转义；
- 空任务图返回合法空图；
- 非法任务图抛 `TaskGraphInvalidError`。

## 2. 精确输出示例

```text
%% graph: G-SMOKE@1.0
flowchart LR
    N0["T-01<br/>Create API contract<br/>READY"]
    N1["T-02<br/>Implement API<br/>READY"]
    N2["T-03<br/>Prepare UI mock<br/>READY"]
    N0 --> N1
```

返回字符串末尾包含一个换行。

## 3. P5 报告生成器

建议创建：

```text
orchestrator/report/flowchart.py
```

实现：

```python
from pathlib import Path

from orchestrator.core.task_graph import TaskGraph


def write_mermaid_flowchart(
    graph: TaskGraph,
    output_path: str | Path,
) -> Path:
    source = graph.to_mermaid()
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    markdown = f"# Task DAG\n\n```mermaid\n{source}```\n"
    path.write_text(markdown, encoding="utf-8")
    return path
```

推荐路径：

```text
artifacts/reports/flowchart.md
```

## 4. demo 接入

完整 DAG 循环结束后，使用最终任务图：

```python
flowchart_path = write_mermaid_flowchart(
    loop_result.graph,
    "artifacts/reports/flowchart.md",
)
```

在 demo 返回值中增加：

```python
{
    "flowchart": str(flowchart_path),
}
```

P5 只接报告生成器；不要修改：

- `schedule()`
- `run_task_graph()`
- 状态机
- P4 `SandboxExecutor`

## 5. 前端展示

前端可以使用 Mermaid 渲染 `graph.to_mermaid()` 的结果，并同时展示：

- `graph_id`
- `version`
- 任务节点和依赖箭头
- 节点状态
- 报告文件路径

前端不要自行遍历 `TaskGraph.tasks` 生成依赖边；以 P1 输出为唯一流程图数据源。

## 6. 错误处理

```python
from orchestrator.core.errors import TaskGraphInvalidError

try:
    source = graph.to_mermaid()
except TaskGraphInvalidError as exc:
    # exc.to_dict()["details"]["issues"] 包含结构化问题
    ...
```

文件写入失败时，报告器应保留原始 `OSError` 信息或转换为报告层错误，不应返回不存在的文件路径。

## 7. P5 测试清单

- 普通多节点图生成成功
- 空任务图生成合法空 Mermaid
- 依赖边与 `TaskGraph` 一致
- 输出中包含任务状态
- 同一依赖不重复
- 引号、HTML 字符和换行被转义
- 非法任务图返回 `TaskGraphInvalidError`
- Markdown 文件名和路径正确
- demo 可以生成 `artifacts/reports/flowchart.md`

## 8. 当前 PR 操作

1. 同步最新 `main`，获取 `TaskGraph.to_mermaid()`。
2. 在现有 P5 PR 分支追加一个提交，不重开大 PR。
3. 提交说明建议：`feat: add Mermaid task graph export`。
4. 更新 P5-09 状态为完成。
5. PR 中附测试命令、生成文件路径和 Mermaid 示例。

接口已冻结，P5 可以直接按本说明实现，无需临时自定义任务图遍历逻辑。
