from dataclasses import replace

import pytest

from orchestrator.core.errors import TaskGraphInvalidError
from orchestrator.core.task_graph import TaskGraph, TaskNode
from orchestrator.core.versioning import RunVersionStore


def graph(dependency=""):
    dependencies = (dependency,) if dependency else ()
    return TaskGraph(
        graph_id="G-VERSION",
        version="1.0",
        tasks=(
            TaskNode(
                task_id="T-01",
                title="Implement",
                role="developer",
            ),
            TaskNode(
                task_id="T-02",
                title="Test",
                role="tester",
                dependencies=dependencies,
            ),
        ),
    )


def test_old_run_reopens_its_original_graph_after_workflow_edit():
    store = RunVersionStore()
    original = graph("T-01")
    snapshot = store.capture(
        run_id="R-001",
        template={"template_id": "TPL-001", "version": "1.0"},
        design_spec={"spec_id": "DS-001", "version": "1.0"},
        graph=original,
    )

    edited = graph("MISSING")
    reopened = store.open_graph("R-001")

    assert snapshot.graph_version == "1.0"
    assert reopened == original
    assert reopened is not edited
    assert reopened.by_id["T-02"].dependencies == ("T-01",)
    assert snapshot.run_id == "R-001"


def test_invalid_graph_cannot_be_locked_or_trial_run():
    store = RunVersionStore()

    with pytest.raises(TaskGraphInvalidError):
        store.capture(
            run_id="R-BAD",
            template={"template_id": "TPL-001", "version": "1.0"},
            design_spec={"spec_id": "DS-001", "version": "1.0"},
            graph=graph("MISSING"),
        )


def test_locked_snapshot_does_not_change_when_caller_reuses_run_id_attempts():
    store = RunVersionStore()
    store.capture(
        run_id="R-001",
        template={"template_id": "TPL-001", "version": "1.0"},
        design_spec={"spec_id": "DS-001", "version": "1.0"},
        graph=graph(),
    )
    first = store.get("R-001")

    with pytest.raises(Exception) as error:
        store.capture(
            run_id="R-001",
            template={"template_id": "TPL-001", "version": "1.1"},
            design_spec={"spec_id": "DS-001", "version": "1.1"},
            graph=replace(graph(), version="1.1"),
        )

    assert error.value.code == "DUPLICATE_RUN_ID"
    assert store.get("R-001") == first


def test_run_artifact_reference_remains_bound_to_old_snapshot():
    store = RunVersionStore()
    store.capture(
        run_id="R-001",
        template={"template_id": "TPL-001", "version": "1.0"},
        design_spec={"spec_id": "DS-001", "version": "1.0"},
        graph=graph(),
    )

    artifact = store.bind_artifact(
        "R-001",
        node_id="T-01",
        attempt_no=1,
        reference="artifacts/code/T-01.py",
    )

    assert artifact.run_id == "R-001"
    assert artifact.node_id == "T-01"
    assert artifact.attempt_no == 1
    assert store.list_artifacts("R-001") == (artifact,)
