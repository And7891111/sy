from orchestrator.core.events import EventJournal, EventType


def test_review_event_names_are_stable():
    assert EventType.REVIEW_STARTED.value == "REVIEW_STARTED"
    assert EventType.REVIEW_OPINION.value == "REVIEW_OPINION"
    assert EventType.REVIEW_CONSENSUS.value == "REVIEW_CONSENSUS"


def test_review_event_payloads_can_be_replayed_in_order():
    journal = EventJournal()

    journal.emit(
        "R-REVIEW",
        EventType.REVIEW_STARTED,
        task_id="T-01",
        payload={"session_id": "RS-01"},
    )
    journal.emit(
        "R-REVIEW",
        EventType.REVIEW_OPINION,
        task_id="T-01",
        payload={
            "session_id": "RS-01",
            "reviewer_id": "security",
            "opinion": {"decision": "REJECT", "reason": "hardcoded secret"},
        },
    )
    journal.emit(
        "R-REVIEW",
        EventType.REVIEW_CONSENSUS,
        task_id="T-01",
        payload={
            "session_id": "RS-01",
            "consensus": {"decision": "ESCALATE", "votes": 3},
        },
    )

    events = journal.list_for_run("R-REVIEW")
    assert [event.event_type for event in events] == [
        EventType.REVIEW_STARTED,
        EventType.REVIEW_OPINION,
        EventType.REVIEW_CONSENSUS,
    ]
    assert events[1].payload["reviewer_id"] == "security"
    assert events[2].payload["consensus"]["decision"] == "ESCALATE"
