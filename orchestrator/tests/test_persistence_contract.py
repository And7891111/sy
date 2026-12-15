from orchestrator.core.events import EventJournal, EventType
from orchestrator.core.run_records import (
    NodeOutcome,
    RunOutcome,
    RunRecorder,
)


class RecordingEventStore:
    def __init__(self):
        self.events = {}

    def append_event(self, event):
        self.events.setdefault(event.run_id, []).append(event)

    def list_events(self, run_id):
        return tuple(self.events.get(run_id, ()))


class RecordingRunStore:
    def __init__(self):
        self.runs = {}
        self.node_runs = {}

    def save_run(self, run):
        self.runs[run.run_id] = run

    def save_node_run(self, run_id, node):
        self.node_runs.setdefault(run_id, {})[
            (node.task_id, node.attempt_no)
        ] = node

    def get_run(self, run_id):
        return self.runs.get(run_id)

    def list_node_runs(self, run_id):
        return tuple(self.node_runs.get(run_id, {}).values())


def test_event_journal_forwards_events_to_stable_store_contract():
    store = RecordingEventStore()
    journal = EventJournal(store=store)

    event = journal.emit("R-001", EventType.RUN_STARTED)

    assert store.list_events("R-001") == (event,)
    assert journal.store is store


def test_run_recorder_forwards_run_and_node_snapshots_to_store():
    journal = EventJournal()
    store = RecordingRunStore()
    recorder = RunRecorder(journal, store=store)

    recorder.start_run("R-001", "G-001", "1.0")
    node = recorder.start_node("R-001", "T-01", {"version": "1.0"})
    recorder.finish_node(
        "R-001",
        "T-01",
        node.attempt_no,
        NodeOutcome.SUCCEEDED,
        result={"artifact": "artifact.md"},
    )
    completed = recorder.finish_run("R-001", RunOutcome.COMPLETED)

    assert store.get_run("R-001") == completed
    persisted_nodes = store.list_node_runs("R-001")
    assert len(persisted_nodes) == 1
    assert persisted_nodes[0].outcome is NodeOutcome.SUCCEEDED
    assert recorder.store is store
