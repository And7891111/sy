"""Immutable run binding for template, Design Spec, and task graph versions."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import asdict, dataclass, fields, is_dataclass
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping

from orchestrator.core.errors import OrchestratorError
from orchestrator.core.scheduler import schedule
from orchestrator.core.task_graph import TaskGraph, require_valid_graph


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_value(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value):
        return {
            item.name: _json_value(getattr(value, item.name))
            for item in fields(value)
        }
    if isinstance(value, Mapping):
        return {
            str(key): _json_value(item)
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        }
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    return value


def content_digest(value: Any) -> str:
    """Return a stable SHA-256 digest for a JSON-compatible structure."""
    encoded = json.dumps(
        _json_value(asdict(value) if is_dataclass(value) else value),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


@dataclass(frozen=True)
class VersionRef:
    identifier: str
    version: str
    digest: str


@dataclass(frozen=True)
class TrialRunResult:
    valid: bool
    ordered_task_ids: tuple[str, ...]
    runnable_task_ids: tuple[str, ...]
    blocked_reasons: dict[str, tuple[str, ...]]


@dataclass(frozen=True)
class ArtifactRef:
    run_id: str
    node_id: str
    attempt_no: int
    reference: str
    created_at: str


@dataclass(frozen=True)
class RunVersionSnapshot:
    run_id: str
    template: VersionRef
    design_spec: VersionRef
    task_graph: VersionRef
    graph: TaskGraph
    created_at: str

    @property
    def template_id(self) -> str:
        return self.template.identifier

    @property
    def template_version(self) -> str:
        return self.template.version

    @property
    def spec_id(self) -> str:
        return self.design_spec.identifier

    @property
    def spec_version(self) -> str:
        return self.design_spec.version

    @property
    def graph_id(self) -> str:
        return self.task_graph.identifier

    @property
    def graph_version(self) -> str:
        return self.task_graph.version


class RunVersionStore:
    """Lock and reopen the exact inputs used by a run."""

    def __init__(self) -> None:
        self._snapshots: dict[str, RunVersionSnapshot] = {}
        self._artifacts: dict[str, list[ArtifactRef]] = {}

    def trial_run(self, graph: TaskGraph) -> TrialRunResult:
        ordered = require_valid_graph(graph)
        scheduled = schedule(graph)
        return TrialRunResult(
            valid=True,
            ordered_task_ids=ordered,
            runnable_task_ids=scheduled.runnable_task_ids,
            blocked_reasons=dict(scheduled.blocked_reasons),
        )

    def capture(
        self,
        *,
        run_id: str,
        template: Mapping[str, Any],
        design_spec: Mapping[str, Any],
        graph: TaskGraph,
    ) -> RunVersionSnapshot:
        if not run_id.strip():
            raise OrchestratorError(
                "运行编号不能为空",
                {},
                code="RUN_ID_REQUIRED",
                http_status=400,
            )
        if run_id in self._snapshots:
            raise OrchestratorError(
                f"运行编号已存在：{run_id}",
                {"run_id": run_id},
                code="DUPLICATE_RUN_ID",
                http_status=409,
            )
        self.trial_run(graph)
        template_id, template_version = self._identity(
            template,
            family="template",
            keys=("template_id", "id"),
        )
        spec_id, spec_version = self._identity(
            design_spec,
            family="spec",
            keys=("spec_id", "design_id", "id"),
        )
        snapshot = RunVersionSnapshot(
            run_id=run_id,
            template=VersionRef(
                template_id,
                template_version,
                content_digest(template),
            ),
            design_spec=VersionRef(
                spec_id,
                spec_version,
                content_digest(design_spec),
            ),
            task_graph=VersionRef(
                graph.graph_id,
                graph.version,
                content_digest(graph),
            ),
            graph=copy.deepcopy(graph),
            created_at=_now(),
        )
        self._snapshots[run_id] = snapshot
        return snapshot

    def get(self, run_id: str) -> RunVersionSnapshot:
        snapshot = self._snapshots.get(run_id)
        if snapshot is None:
            raise OrchestratorError(
                "找不到运行版本快照",
                {"run_id": run_id},
                code="RUN_SNAPSHOT_NOT_FOUND",
                http_status=404,
            )
        return snapshot

    def open_graph(self, run_id: str) -> TaskGraph:
        return copy.deepcopy(self.get(run_id).graph)

    def bind_artifact(
        self,
        run_id: str,
        *,
        node_id: str,
        attempt_no: int,
        reference: str,
    ) -> ArtifactRef:
        self.get(run_id)
        if not node_id.strip() or attempt_no < 1 or not reference.strip():
            raise OrchestratorError(
                "产物引用必须包含节点、尝试编号和地址",
                {
                    "run_id": run_id,
                    "node_id": node_id,
                    "attempt_no": attempt_no,
                    "reference": reference,
                },
                code="ARTIFACT_REFERENCE_INVALID",
                http_status=422,
            )
        key = (node_id, attempt_no, reference)
        existing = self._artifacts.setdefault(run_id, [])
        if any(
            (item.node_id, item.attempt_no, item.reference) == key
            for item in existing
        ):
            raise OrchestratorError(
                "产物引用已存在",
                {
                    "run_id": run_id,
                    "node_id": node_id,
                    "attempt_no": attempt_no,
                    "reference": reference,
                },
                code="DUPLICATE_ARTIFACT_REFERENCE",
                http_status=409,
            )
        artifact = ArtifactRef(
            run_id=run_id,
            node_id=node_id,
            attempt_no=attempt_no,
            reference=reference,
            created_at=_now(),
        )
        existing.append(artifact)
        return artifact

    def list_artifacts(self, run_id: str) -> tuple[ArtifactRef, ...]:
        self.get(run_id)
        return tuple(self._artifacts.get(run_id, ()))

    def list_runs(self) -> tuple[RunVersionSnapshot, ...]:
        return tuple(self._snapshots.values())

    @staticmethod
    def _identity(
        value: Mapping[str, Any],
        *,
        family: str,
        keys: tuple[str, ...],
    ) -> tuple[str, str]:
        identifier = next(
            (str(value[key]).strip() for key in keys if value.get(key)),
            "",
        )
        version = str(value.get("version") or "").strip()
        if not identifier or not version:
            raise OrchestratorError(
                f"{family} 必须提供编号和 version",
                {"family": family, "payload": dict(value)},
                code="VERSION_BINDING_INVALID",
                http_status=422,
            )
        return identifier, version
