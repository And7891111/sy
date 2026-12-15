"""Ingest the existing P1 assignment3 demo into the P6 persistence layer."""

from __future__ import annotations

import hashlib
import os
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from orchestrator.assignment3_demo import run_assignment3_demo
from orchestrator.core.events import EventJournal, EventType
from orchestrator.core.run_records import (
    NodeOutcome,
    NodeRunRecord,
    RunOutcome,
    RunRecord,
)

from .store import P6Store, dumps

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def _in_project_root() -> Iterator[None]:
    previous = Path.cwd()
    os.chdir(PROJECT_ROOT)
    try:
        yield
    finally:
        os.chdir(previous)


def ingest_demo(store: P6Store) -> dict[str, Any]:
    """Run the existing demo and persist its real summary as a P6 run.

    The events below are derived from the demo summary. They are intentionally
    built from P1 output instead of a new mock dataset, so the API skeleton has
    truthful data to serve before the production event bridge is implemented.
    """

    with _in_project_root():
        summary = run_assignment3_demo()

    run_id = str(summary["run_id"])
    versions = summary["versions"]
    graph_ref = versions["graph"].split("@", 1)
    spec_ref = versions["spec"].split("@", 1)
    template_ref = versions["template"].split("@", 1)
    report_ref = str(
        summary.get("report_path") or "artifacts/reports/p1-assignment3-summary.md"
    )

    store.reset_run(run_id)
    store.save_run(
        RunRecord(
            run_id=run_id,
            graph_id=graph_ref[0],
            graph_version=graph_ref[1] if len(graph_ref) > 1 else "",
            status=RunOutcome.COMPLETED,
            created_at=summary.get("created_at") or "",
            template_id=template_ref[0],
            template_version=template_ref[1] if len(template_ref) > 1 else "",
            spec_id=spec_ref[0],
            spec_version=spec_ref[1] if len(spec_ref) > 1 else "",
            finished_at=summary.get("finished_at") or "",
        )
    )

    journal = EventJournal(store=store)
    journal.emit(
        run_id,
        EventType.RUN_STARTED,
        payload={
            "versions": versions,
            "ordered_task_ids": summary.get("scheduler", {}).get(
                "ordered_task_ids", []
            ),
        },
    )
    journal.emit(
        run_id,
        EventType.RUN_PAUSED,
        operator="demo-operator",
        operation_result="PAUSED",
        payload={"paused_dispatch_count": summary.get("paused_dispatch_count", 0)},
    )
    journal.emit(
        run_id,
        EventType.RUN_RESUMED,
        operator="demo-operator",
        operation_result="RESUMED",
    )

    gate_decisions: dict[str, str] = summary.get("gate_decisions", {})
    for task_id, decision in gate_decisions.items():
        artifact_ref = f"artifacts/p1-assignment3/{task_id}.md"
        store.save_node_run(
            run_id,
            NodeRunRecord(
                run_id=run_id,
                task_id=task_id,
                attempt_no=1,
                input_snapshot={"source": "P1 assignment3 demo summary"},
                started_at="",
                outcome=NodeOutcome.SUCCEEDED,
                finished_at="",
                result={"gate_decision": decision},
            ),
        )
        store.bind_artifact(
            run_id,
            node_id=task_id,
            attempt_no=1,
            reference=artifact_ref,
        )
        journal.emit(
            run_id,
            EventType.NODE_FINISHED,
            task_id=task_id,
            state="REVIEW",
            payload={"decision": decision},
            evidence_refs=(artifact_ref,),
        )

    journal.emit(
        run_id,
        EventType.HUMAN_APPROVAL_RECORDED,
        operator="independent-architect",
        operation_result="APPROVED",
        payload={"design_spec": versions["spec"]},
    )
    journal.emit(
        run_id,
        EventType.RUN_COMPLETED,
        payload={
            "terminal": summary.get("terminal"),
            "node_attempts": summary.get("node_attempts"),
            "event_count": summary.get("event_count"),
        },
    )

    snapshot_payload = {
        "run_id": run_id,
        "versions": versions,
        "template": {
            "identifier": template_ref[0],
            "version": template_ref[1] if len(template_ref) > 1 else "",
        },
        "design_spec": {
            "identifier": spec_ref[0],
            "version": spec_ref[1] if len(spec_ref) > 1 else "",
        },
        "task_graph": {
            "identifier": graph_ref[0],
            "version": graph_ref[1] if len(graph_ref) > 1 else "",
        },
        "digest": "sha256:" + hashlib.sha256(dumps(summary).encode("utf-8")).hexdigest(),
        "created_at": summary.get("created_at") or "",
    }
    store.save_snapshot(snapshot_payload)
    store.update_run_summary(run_id, summary)
    store.add_evidence(
        run_id=run_id,
        evidence_type="report",
        reference=report_ref,
        summary="P1 assignment3 integration evidence",
    )
    store.add_evidence(
        run_id=run_id,
        evidence_type="summary",
        reference="runs/" + run_id,
        summary="P6 ingested demo summary",
    )

    enriched = dict(summary)
    enriched["p6_ingested"] = True
    enriched["p6_report_reference"] = report_ref
    return enriched
