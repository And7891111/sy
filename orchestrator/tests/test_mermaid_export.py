import pytest

from orchestrator.core.errors import TaskGraphInvalidError
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus


def graph(*tasks, graph_id="G-SMOKE", version="1.0"):
    return TaskGraph(graph_id=graph_id, version=version, tasks=tuple(tasks))


def test_to_mermaid_exports_nodes_and_dependency_edges():
    value = graph(
        TaskNode(
            "T-01",
            "Create API contract",
            "architect",
            status=TaskStatus.READY,
        ),
        TaskNode(
            "T-02",
            "Implement API",
            "backend",
            status=TaskStatus.READY,
            dependencies=("T-01",),
        ),
        TaskNode(
            "T-03",
            "Prepare UI mock",
            "frontend",
            status=TaskStatus.PLANNED,
        ),
    )

    assert value.to_mermaid() == (
        '%% graph: G-SMOKE@1.0\n'
        "flowchart LR\n"
        '    N0["T-01<br/>Create API contract<br/>READY"]\n'
        '    N1["T-02<br/>Implement API<br/>READY"]\n'
        '    N2["T-03<br/>Prepare UI mock<br/>PLANNED"]\n'
        "    N0 --> N1\n"
    )


def test_to_mermaid_handles_empty_graph():
    assert graph(graph_id="G-EMPTY").to_mermaid() == (
        "%% graph: G-EMPTY@1.0\n"
        "flowchart LR\n"
    )


def test_to_mermaid_escapes_user_text_and_duplicate_dependencies():
    value = graph(
        TaskNode("T-01", 'Plan "A" & <B>', "pm"),
        TaskNode(
            "T-02",
            "Build\nAPI",
            "backend",
            dependencies=("T-01", "T-01"),
        ),
    )

    output = value.to_mermaid()

    assert 'N0["T-01<br/>Plan &quot;A&quot; &amp; &lt;B&gt;<br/>PLANNED"]' in output
    assert 'N1["T-02<br/>Build<br/>API<br/>PLANNED"]' in output
    assert output.count("N0 --> N1") == 1


def test_to_mermaid_is_deterministic():
    value = graph(
        TaskNode("T-01", "A", "pm"),
        TaskNode("T-02", "B", "dev", dependencies=("T-01",)),
    )

    assert value.to_mermaid() == value.to_mermaid()


def test_to_mermaid_rejects_invalid_graph():
    value = graph(TaskNode("T-01", "A", "pm", dependencies=("MISSING",)))

    with pytest.raises(TaskGraphInvalidError):
        value.to_mermaid()
