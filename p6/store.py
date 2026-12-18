"""P6 SQLite persistence layer.

This module implements the EventStore / RunStore protocols already declared by
P1, so runtime events and run records can survive a process restart.
"""

from __future__ import annotations

import functools
import json
import os
import sqlite3
import threading
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from orchestrator.core.events import EventType, RuntimeEvent
from orchestrator.core.run_records import (
    NodeOutcome,
    NodeRunRecord,
    RunOutcome,
    RunRecord,
)
from orchestrator.core.versioning import RunVersionSnapshot

DEFAULT_DB_PATH = Path("data/p6.sqlite3")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, (tuple, set, frozenset)):
        return list(value)
    return value


def _json_default(value: Any) -> Any:
    converted = _value(value)
    if converted is value:
        raise TypeError(f"无法序列化为 JSON：{type(value).__name__}")
    return converted


def dumps(value: Any) -> str:
    return json.dumps(
        _value(value),
        ensure_ascii=False,
        sort_keys=True,
        default=_json_default,
        separators=(",", ":"),
    )


def loads(text: str | None, default: Any) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


class P6Store:
    """SQLite-backed implementation of the P1 persistence contracts."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        configured = db_path or os.environ.get("P6_DB_PATH", str(DEFAULT_DB_PATH))
        self.db_path = Path(configured)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.connection = sqlite3.connect(
            str(self.db_path), check_same_thread=False
        )
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.initialize()

    def initialize(self) -> None:
        self.connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                graph_id TEXT,
                graph_version TEXT,
                template_id TEXT,
                template_version TEXT,
                spec_id TEXT,
                spec_version TEXT,
                created_at TEXT,
                finished_at TEXT,
                summary_json TEXT DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS nodes (
                run_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                attempt_no INTEGER NOT NULL,
                outcome TEXT,
                started_at TEXT,
                finished_at TEXT,
                input_json TEXT,
                result_json TEXT,
                error_json TEXT,
                PRIMARY KEY (run_id, task_id, attempt_no)
            );

            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL,
                sequence INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                timestamp TEXT,
                task_id TEXT,
                payload_json TEXT,
                state TEXT,
                evidence_refs_json TEXT,
                operator TEXT,
                operation_result TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_events_run_sequence
                ON events(run_id, sequence);

            CREATE TABLE IF NOT EXISTS artifacts (
                run_id TEXT NOT NULL,
                node_id TEXT NOT NULL,
                attempt_no INTEGER NOT NULL,
                reference TEXT NOT NULL,
                created_at TEXT,
                PRIMARY KEY (run_id, node_id, attempt_no, reference)
            );

            CREATE TABLE IF NOT EXISTS interventions (
                intervention_id TEXT PRIMARY KEY,
                run_id TEXT NOT NULL,
                task_id TEXT,
                kind TEXT,
                status TEXT,
                operator TEXT,
                decision TEXT,
                comment TEXT,
                created_at TEXT,
                resolved_at TEXT
            );

            CREATE TABLE IF NOT EXISTS evidence (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                evidence_type TEXT NOT NULL,
                reference TEXT NOT NULL,
                summary TEXT,
                created_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_evidence_run
                ON evidence(run_id);

            CREATE TABLE IF NOT EXISTS snapshots (
                run_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS spec_confirmations (
                spec_id TEXT PRIMARY KEY,
                task_id TEXT,
                title TEXT,
                confirmed_at TEXT NOT NULL,
                stages_json TEXT DEFAULT '[]',
                requirement_baseline_json TEXT,
                created_at TEXT
            );
            """
        )
        self.connection.commit()

    # --- RunStore protocol -------------------------------------------------

    def save_run(self, run: RunRecord) -> None:
        self.connection.execute(
            """
            INSERT INTO runs (
                run_id, status, graph_id, graph_version, template_id,
                template_version, spec_id, spec_version, created_at,
                finished_at, summary_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                status=excluded.status,
                graph_id=excluded.graph_id,
                graph_version=excluded.graph_version,
                template_id=excluded.template_id,
                template_version=excluded.template_version,
                spec_id=excluded.spec_id,
                spec_version=excluded.spec_version,
                created_at=excluded.created_at,
                finished_at=excluded.finished_at,
                summary_json=excluded.summary_json
            """,
            (
                run.run_id,
                _value(run.status),
                run.graph_id,
                run.graph_version,
                run.template_id,
                run.template_version,
                run.spec_id,
                run.spec_version,
                run.created_at,
                run.finished_at,
                "{}",
            ),
        )
        self.connection.commit()

    def save_node_run(self, run_id: str, node: NodeRunRecord) -> None:
        self.connection.execute(
            """
            INSERT INTO nodes (
                run_id, task_id, attempt_no, outcome, started_at,
                finished_at, input_json, result_json, error_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(run_id, task_id, attempt_no) DO UPDATE SET
                outcome=excluded.outcome,
                started_at=excluded.started_at,
                finished_at=excluded.finished_at,
                input_json=excluded.input_json,
                result_json=excluded.result_json,
                error_json=excluded.error_json
            """,
            (
                run_id,
                node.task_id,
                node.attempt_no,
                _value(node.outcome) if node.outcome else None,
                node.started_at,
                node.finished_at,
                dumps(node.input_snapshot),
                dumps(node.result) if node.result is not None else None,
                dumps(node.error) if node.error is not None else None,
            ),
        )
        self.connection.commit()

    def get_run(self, run_id: str) -> RunRecord | None:
        row = self.connection.execute(
            "SELECT * FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            return None
        return RunRecord(
            run_id=row["run_id"],
            graph_id=row["graph_id"],
            graph_version=row["graph_version"],
            status=RunOutcome(row["status"]),
            created_at=row["created_at"],
            template_id=row["template_id"],
            template_version=row["template_version"],
            spec_id=row["spec_id"],
            spec_version=row["spec_version"],
            finished_at=row["finished_at"],
            node_runs=self.list_node_runs(run_id),
        )

    def list_node_runs(self, run_id: str) -> tuple[NodeRunRecord, ...]:
        rows = self.connection.execute(
            """
            SELECT * FROM nodes
            WHERE run_id = ?
            ORDER BY task_id, attempt_no
            """,
            (run_id,),
        ).fetchall()
        return tuple(
            NodeRunRecord(
                run_id=row["run_id"],
                task_id=row["task_id"],
                attempt_no=row["attempt_no"],
                input_snapshot=loads(row["input_json"], {}),
                started_at=row["started_at"],
                outcome=NodeOutcome(row["outcome"]) if row["outcome"] else None,
                finished_at=row["finished_at"],
                result=loads(row["result_json"], None),
                error=loads(row["error_json"], None),
            )
            for row in rows
        )

    def list_runs(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT * FROM runs ORDER BY created_at DESC, run_id DESC"
        ).fetchall()
        return [
            {
                "run_id": row["run_id"],
                "status": row["status"],
                "graph_id": row["graph_id"],
                "graph_version": row["graph_version"],
                "template_id": row["template_id"],
                "template_version": row["template_version"],
                "spec_id": row["spec_id"],
                "spec_version": row["spec_version"],
                "created_at": row["created_at"],
                "finished_at": row["finished_at"],
                "node_count": len(self.list_node_runs(row["run_id"])),
                "event_count": len(self.list_events(row["run_id"])),
            }
            for row in rows
        ]

    def update_run_summary(self, run_id: str, summary: dict[str, Any]) -> None:
        self.connection.execute(
            "UPDATE runs SET summary_json = ? WHERE run_id = ?",
            (dumps(summary), run_id),
        )
        self.connection.commit()

    def get_run_summary(self, run_id: str) -> dict[str, Any]:
        row = self.connection.execute(
            "SELECT summary_json FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            return {}
        return loads(row["summary_json"], {})

    # --- EventStore protocol -----------------------------------------------

    def append_event(self, event: RuntimeEvent) -> None:
        self.connection.execute(
            """
            INSERT INTO events (
                event_id, run_id, sequence, event_type, timestamp,
                task_id, payload_json, state, evidence_refs_json,
                operator, operation_result
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(event_id) DO UPDATE SET
                run_id=excluded.run_id,
                sequence=excluded.sequence,
                event_type=excluded.event_type,
                timestamp=excluded.timestamp,
                task_id=excluded.task_id,
                payload_json=excluded.payload_json,
                state=excluded.state,
                evidence_refs_json=excluded.evidence_refs_json,
                operator=excluded.operator,
                operation_result=excluded.operation_result
            """,
            (
                event.event_id,
                event.run_id,
                event.sequence,
                _value(event.event_type),
                event.timestamp,
                event.task_id,
                dumps(event.payload),
                event.state,
                dumps(event.evidence_refs),
                event.operator,
                event.operation_result,
            ),
        )
        self.connection.commit()

    def list_events(self, run_id: str, since: int = 0) -> tuple[RuntimeEvent, ...]:
        rows = self.connection.execute(
            """
            SELECT * FROM events
            WHERE run_id = ? AND sequence > ?
            ORDER BY sequence
            """,
            (run_id, since),
        ).fetchall()
        return tuple(
            RuntimeEvent(
                event_id=row["event_id"],
                run_id=row["run_id"],
                sequence=row["sequence"],
                event_type=EventType(row["event_type"]),
                timestamp=row["timestamp"],
                task_id=row["task_id"],
                payload=loads(row["payload_json"], {}),
                state=row["state"],
                evidence_refs=tuple(loads(row["evidence_refs_json"], [])),
                operator=row["operator"],
                operation_result=row["operation_result"],
            )
            for row in rows
        )

    # --- Artifacts, interventions and evidence ----------------------------

    def bind_artifact(
        self,
        run_id: str,
        *,
        node_id: str,
        attempt_no: int,
        reference: str,
    ) -> None:
        self.connection.execute(
            """
            INSERT OR REPLACE INTO artifacts (
                run_id, node_id, attempt_no, reference, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (run_id, node_id, attempt_no, reference, _now()),
        )
        self.connection.commit()

    def list_artifacts(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT * FROM artifacts
            WHERE run_id = ?
            ORDER BY node_id, attempt_no, reference
            """,
            (run_id,),
        ).fetchall()
        return [
            {
                "run_id": row["run_id"],
                "node_id": row["node_id"],
                "attempt_no": row["attempt_no"],
                "reference": row["reference"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def record_intervention(
        self,
        *,
        intervention_id: str,
        run_id: str,
        task_id: str | None = None,
        kind: str = "approval",
        status: str = "open",
        operator: str | None = None,
        decision: str | None = None,
        comment: str | None = None,
    ) -> None:
        self.connection.execute(
            """
            INSERT INTO interventions (
                intervention_id, run_id, task_id, kind, status,
                operator, decision, comment, created_at, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(intervention_id) DO UPDATE SET
                status=excluded.status,
                operator=excluded.operator,
                decision=excluded.decision,
                comment=excluded.comment,
                resolved_at=excluded.resolved_at
            """,
            (
                intervention_id,
                run_id,
                task_id,
                kind,
                status,
                operator,
                decision,
                comment,
                _now(),
                _now() if status.lower() in {"resolved", "approved", "rejected"} else None,
            ),
        )
        self.connection.commit()

    def confirm_spec(
        self,
        *,
        spec_id: str,
        task_id: str | None = None,
        title: str = "",
        confirmed_at: str | None = None,
        stages: Any = None,
        requirement_baseline: Any = None,
    ) -> dict[str, Any]:
        """Persist a spec confirmation event; repeated calls are idempotent."""
        confirmed = confirmed_at or _now()
        existing = self.connection.execute(
            "SELECT created_at FROM spec_confirmations WHERE spec_id = ?", (spec_id,)
        ).fetchone()
        created_at = existing["created_at"] if existing else _now()
        self.connection.execute(
            """
            INSERT INTO spec_confirmations (
                spec_id, task_id, title, confirmed_at,
                stages_json, requirement_baseline_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(spec_id) DO UPDATE SET
                task_id=excluded.task_id,
                title=excluded.title,
                confirmed_at=excluded.confirmed_at,
                stages_json=excluded.stages_json,
                requirement_baseline_json=excluded.requirement_baseline_json
            """,
            (
                spec_id,
                task_id,
                title,
                confirmed,
                dumps(stages or []),
                dumps(requirement_baseline) if requirement_baseline is not None else None,
                created_at,
            ),
        )
        self.connection.commit()
        return {
            "spec_id": spec_id,
            "task_id": task_id,
            "title": title,
            "confirmed_at": confirmed,
            "stages": stages or [],
            "requirement_baseline": requirement_baseline,
            "created_at": created_at,
        }

    def get_spec(self, spec_id: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT * FROM spec_confirmations WHERE spec_id = ?", (spec_id,)
        ).fetchone()
        if row is None:
            return None
        record = dict(row)
        record["stages"] = loads(record.pop("stages_json"), [])
        record["requirement_baseline"] = loads(
            record.pop("requirement_baseline_json"), None
        )
        return record

    def list_specs(self) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            "SELECT spec_id FROM spec_confirmations ORDER BY created_at, spec_id"
        ).fetchall()
        return [self.get_spec(row["spec_id"]) for row in rows]

    def list_interventions(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT * FROM interventions
            WHERE run_id = ?
            ORDER BY created_at
            """,
            (run_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def add_evidence(
        self,
        *,
        run_id: str,
        evidence_type: str,
        reference: str,
        summary: str = "",
    ) -> int:
        cursor = self.connection.execute(
            """
            INSERT INTO evidence (run_id, evidence_type, reference, summary, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (run_id, evidence_type, reference, summary, _now()),
        )
        self.connection.commit()
        return int(cursor.lastrowid)

    def list_evidence(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.connection.execute(
            """
            SELECT * FROM evidence
            WHERE run_id = ?
            ORDER BY id
            """,
            (run_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def search_evidence(self, query: str) -> list[dict[str, Any]]:
        term = f"%{query}%"
        rows = self.connection.execute(
            """
            SELECT * FROM evidence
            WHERE run_id LIKE ? OR evidence_type LIKE ? OR reference LIKE ? OR summary LIKE ?
            ORDER BY id DESC
            """,
            (term, term, term, term),
        ).fetchall()
        return [dict(row) for row in rows]

    # --- Version snapshots -------------------------------------------------

    def save_snapshot(self, snapshot: RunVersionSnapshot | dict[str, Any]) -> None:
        if isinstance(snapshot, RunVersionSnapshot):
            payload: dict[str, Any] = {
                "run_id": snapshot.run_id,
                "template": asdict(snapshot.template),
                "design_spec": asdict(snapshot.design_spec),
                "task_graph": asdict(snapshot.task_graph),
                "graph": asdict(snapshot.graph),
                "created_at": snapshot.created_at,
            }
        else:
            payload = dict(snapshot)
        run_id = str(payload.get("run_id") or "")
        if not run_id:
            raise ValueError("快照必须包含 run_id")
        self.connection.execute(
            """
            INSERT INTO snapshots (run_id, payload_json, created_at)
            VALUES (?, ?, ?)
            ON CONFLICT(run_id) DO UPDATE SET
                payload_json=excluded.payload_json,
                created_at=excluded.created_at
            """,
            (run_id, dumps(payload), payload.get("created_at") or _now()),
        )
        self.connection.commit()

    def get_snapshot(self, run_id: str) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT payload_json FROM snapshots WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            return None
        return loads(row["payload_json"], {})

    def counts(self) -> dict[str, int]:
        result: dict[str, int] = {}
        for table in (
            "runs",
            "nodes",
            "events",
            "artifacts",
            "interventions",
            "evidence",
            "snapshots",
            "spec_confirmations",
        ):
            row = self.connection.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()
            result[table] = int(row["n"])
        return result

    def reset_run(self, run_id: str) -> None:
        """Remove all persisted rows for a run so re-ingestion is idempotent."""
        for table in (
            "events",
            "nodes",
            "artifacts",
            "interventions",
            "evidence",
            "snapshots",
            "runs",
        ):
            self.connection.execute(f"DELETE FROM {table} WHERE run_id = ?", (run_id,))
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()


def _synchronized(method):
    """Serialize SQLite access because the API uses a threaded HTTP server."""

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper


for _name in (
    "initialize",
    "save_run",
    "save_node_run",
    "get_run",
    "list_node_runs",
    "list_runs",
    "update_run_summary",
    "get_run_summary",
    "append_event",
    "list_events",
    "bind_artifact",
    "list_artifacts",
    "confirm_spec",
    "get_spec",
    "list_specs",
    "record_intervention",
    "list_interventions",
    "add_evidence",
    "list_evidence",
    "search_evidence",
    "save_snapshot",
    "get_snapshot",
    "counts",
    "reset_run",
    "close",
):
    setattr(P6Store, _name, _synchronized(getattr(P6Store, _name)))
