from concurrent.futures import ThreadPoolExecutor

from orchestrator.core.events import EventJournal, EventType


def test_event_journal_assigns_ordered_sequence_per_run():
    journal = EventJournal()

    first = journal.emit("R-001", EventType.RUN_STARTED)
    second = journal.emit(
        "R-001",
        EventType.NODE_STARTED,
        task_id="T-01",
        payload={"attempt_no": 1},
    )

    assert first.sequence == 1
    assert second.sequence == 2
    assert second.event_id == "R-001-000002"
    assert second.task_id == "T-01"
    assert journal.list_for_run("R-001") == (first, second)
    assert journal.list_for_run("R-002") == ()


def test_event_journal_serializes_concurrent_writes():
    journal = EventJournal()

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(
            pool.map(
                lambda index: journal.emit(
                    "R-CONCURRENT",
                    EventType.NODE_FINISHED,
                    task_id=f"T-{index:02d}",
                ),
                range(40),
            )
        )

    events = journal.list_for_run("R-CONCURRENT")
    assert len(events) == 40
    assert [event.sequence for event in events] == list(range(1, 41))
    assert len({event.event_id for event in events}) == 40
