import pytest

from orchestrator.core.errors import OrchestratorError
from orchestrator.core.events import EventJournal, EventType
from orchestrator.core.run_records import (
    NodeOutcome,
    RunOutcome,
    RunRecorder,
)


def test_run_recorder_tracks_node_attempt_and_events():
    journal = EventJournal()
    recorder = RunRecorder(journal)

    run = recorder.start_run(
        run_id="R-001",
        graph_id="G-001",
        graph_version="1.0",
    )
    node = recorder.start_node(
        run_id="R-001",
        task_id="T-01",
        input_snapshot={"spec_version": "V1.0"},
    )
    recorder.finish_node(
        run_id="R-001",
        task_id="T-01",
        attempt_no=node.attempt_no,
        outcome=NodeOutcome.SUCCEEDED,
        result={"artifact": "task.md"},
    )
    completed = recorder.finish_run("R-001", RunOutcome.COMPLETED)

    assert run.status is RunOutcome.RUNNING
    assert node.attempt_no == 1
    assert completed.status is RunOutcome.COMPLETED
    assert len(completed.node_runs) == 1
    assert completed.node_runs[0].outcome is NodeOutcome.SUCCEEDED
    assert completed.node_runs[0].result == {"artifact": "task.md"}
    assert [event.event_type for event in journal.list_for_run("R-001")] == [
        EventType.RUN_STARTED,
        EventType.NODE_STARTED,
        EventType.NODE_FINISHED,
        EventType.RUN_COMPLETED,
    ]


def test_second_attempt_gets_next_attempt_number():
    recorder = RunRecorder(EventJournal())
    recorder.start_run("R-001", "G-001", "1.0")

    first = recorder.start_node("R-001", "T-01", {})
    recorder.finish_node("R-001", "T-01", first.attempt_no, NodeOutcome.FAILED)
    second = recorder.start_node("R-001", "T-01", {})

    assert first.attempt_no == 1
    assert second.attempt_no == 2


def test_finished_run_cannot_be_finished_twice():
    recorder = RunRecorder(EventJournal())
    recorder.start_run("R-001", "G-001", "1.0")
    recorder.finish_run("R-001", RunOutcome.COMPLETED)

    with pytest.raises(OrchestratorError) as error:
        recorder.finish_run("R-001", RunOutcome.FAILED)

    assert error.value.code == "RUN_ALREADY_FINISHED"
