from orchestrator.core.task_graph import (
    TaskGraph,
    TaskNode,
    TaskStatus,
    topological_order,
    validate_task_graph,
)


def task(task_id, dependencies=(), priority=100, status=TaskStatus.PLANNED):
    return TaskNode(
        task_id=task_id,
        title=f"Task {task_id}",
        role="backend",
        status=status,
        dependencies=tuple(dependencies),
        priority=priority,
    )


def graph(*tasks):
    return TaskGraph(graph_id="G-001", version="1.0", tasks=tuple(tasks))


def test_empty_graph_is_valid_and_has_empty_topology():
    result = validate_task_graph(graph())

    assert result.valid is True
    assert result.issues == ()
    assert topological_order(graph()) == ()


def test_duplicate_task_ids_are_rejected():
    result = validate_task_graph(graph(task("T-01"), task("T-01")))

    assert result.valid is False
    assert result.issues[0].code == "DUPLICATE_TASK_ID"
    assert result.issues[0].task_id == "T-01"


def test_unknown_dependency_is_rejected():
    result = validate_task_graph(graph(task("T-02", ["T-01"])))

    assert result.valid is False
    assert result.issues[0].code == "UNKNOWN_DEPENDENCY"
    assert result.issues[0].details["missing_dependency_id"] == "T-01"


def test_self_dependency_is_rejected():
    result = validate_task_graph(graph(task("T-01", ["T-01"])))

    assert result.valid is False
    assert result.issues[0].code == "SELF_DEPENDENCY"


def test_cycle_is_rejected_with_involved_task_ids():
    result = validate_task_graph(
        graph(
            task("T-01", ["T-02"]),
            task("T-02", ["T-01"]),
        )
    )

    assert result.valid is False
    assert result.issues[0].code == "CYCLIC_DEPENDENCY"
    assert set(result.issues[0].details["cycle_task_ids"]) == {"T-01", "T-02"}


def test_topological_order_respects_dependencies():
    value = graph(
        task("T-03", ["T-01", "T-02"]),
        task("T-02", ["T-01"]),
        task("T-01"),
    )

    assert topological_order(value) == ("T-01", "T-02", "T-03")
