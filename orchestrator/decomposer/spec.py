"""已确认规格（ConfirmedSpec）的输入契约与解析。

P2 分解服务的输入物：需求录入与规格确认阶段产出的结构化规格。
规格不合法时按设计文档口径返回 EMPTY_SPEC（400）或 PAYLOAD_TOO_LARGE（413）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from orchestrator.decomposer.errors import SpecInvalidError

# 规格正文上限（与设计文档 1.3 节 code_diff 上限保持一致：128KB）
MAX_SPEC_BYTES = 128 * 1024


@dataclass(frozen=True)
class RequirementSource:
    """规格内的需求基线条目，用于把任务回查到需求与验收编号。"""

    requirement_id: str
    title: str
    acceptance_ids: tuple[str, ...] = ()
    description: str = ""
    priority: int = 100
    source_refs: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "requirement_id": self.requirement_id,
            "title": self.title,
            "acceptance_ids": list(self.acceptance_ids),
            "description": self.description,
            "priority": self.priority,
            "source_refs": list(self.source_refs),
        }


@dataclass(frozen=True)
class SpecStage:
    """规格中的一个阶段（分解后一一对应一个任务）。"""

    stage_id: str
    name: str
    role: str
    deliverable: str = ""
    depends_on: tuple[str, ...] = ()
    optional: bool = False
    priority: int = 100
    acceptance_criteria: tuple[str, ...] = ()
    requirement_ids: tuple[str, ...] = ()
    acceptance_ids: tuple[str, ...] = ()
    test_ids: tuple[str, ...] = ()
    source_refs: tuple[str, ...] = ()
    skip_condition: str = ""
    wbs_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage_id": self.stage_id,
            "name": self.name,
            "role": self.role,
            "deliverable": self.deliverable,
            "depends_on": list(self.depends_on),
            "optional": self.optional,
            "priority": self.priority,
            "acceptance_criteria": list(self.acceptance_criteria),
            "requirement_ids": list(self.requirement_ids),
            "acceptance_ids": list(self.acceptance_ids),
            "test_ids": list(self.test_ids),
            "source_refs": list(self.source_refs),
            "skip_condition": self.skip_condition,
            "wbs_id": self.wbs_id,
        }


@dataclass(frozen=True)
class ConfirmedSpec:
    """已确认规格：分解器的唯一输入。"""

    spec_id: str
    title: str
    description: str
    stages: tuple[SpecStage, ...] = ()
    context: dict[str, str] = field(default_factory=dict)
    template_id: str = ""
    requirements: tuple[RequirementSource, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "spec_id": self.spec_id,
            "template_id": self.template_id,
            "title": self.title,
            "description": self.description,
            "stages": [stage.to_dict() for stage in self.stages],
            "context": dict(self.context),
            "requirements": [item.to_dict() for item in self.requirements],
        }


def _require_str(payload: Mapping[str, Any], key: str) -> str:
    value = payload.get(key)
    if value is None or not str(value).strip():
        raise SpecInvalidError(
            f"规格缺少必填字段 {key}",
            {"missing_field": key},
            code="EMPTY_SPEC",
            http_status=400,
        )
    return str(value).strip()


def _string_tuple(value: Any, field_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise SpecInvalidError(
            f"{field_name} 必须是字符串数组",
            {"field": field_name},
            code="SPEC_STAGE_INVALID",
            http_status=400,
        )
    return tuple(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))


def _parse_requirement(raw: Any, index: int) -> RequirementSource:
    if not isinstance(raw, Mapping):
        raise SpecInvalidError(
            f"第 {index + 1} 条需求必须是对象",
            {"requirement_index": index},
            code="SPEC_REQUIREMENT_INVALID",
            http_status=400,
        )
    requirement_id = str(raw.get("requirement_id") or "").strip()
    if not requirement_id:
        raise SpecInvalidError(
            f"第 {index + 1} 条需求缺少 requirement_id",
            {"requirement_index": index},
            code="SPEC_REQUIREMENT_INVALID",
            http_status=400,
        )
    try:
        priority = int(raw.get("priority", 100))
    except (TypeError, ValueError) as exc:
        raise SpecInvalidError(
            f"需求 {requirement_id} 的 priority 必须是整数",
            {"requirement_id": requirement_id},
            code="SPEC_REQUIREMENT_INVALID",
            http_status=400,
        ) from exc
    return RequirementSource(
        requirement_id=requirement_id,
        title=str(raw.get("title") or requirement_id).strip(),
        acceptance_ids=_string_tuple(raw.get("acceptance_ids"), "acceptance_ids"),
        description=str(raw.get("description") or "").strip(),
        priority=priority,
        source_refs=_string_tuple(raw.get("source_refs"), "source_refs"),
    )


def _parse_stage(raw: Any, index: int) -> SpecStage:
    if not isinstance(raw, Mapping):
        raise SpecInvalidError(
            f"第 {index} 个阶段必须是对象",
            {"stage_index": index},
            code="SPEC_STAGE_INVALID",
            http_status=400,
        )
    stage_id = str(raw.get("stage_id") or f"S-{index + 1:02d}").strip()
    name = str(raw.get("name") or "").strip()
    role = str(raw.get("role") or "").strip()
    if not name:
        raise SpecInvalidError(
            f"阶段 {stage_id} 缺少名称",
            {"stage_id": stage_id},
            code="SPEC_STAGE_INVALID",
            http_status=400,
        )
    if not role:
        raise SpecInvalidError(
            f"阶段 {stage_id} 缺少执行角色",
            {"stage_id": stage_id},
            code="SPEC_STAGE_INVALID",
            http_status=400,
        )
    try:
        priority = int(raw.get("priority", 100))
    except (TypeError, ValueError) as exc:
        raise SpecInvalidError(
            f"阶段 {stage_id} 的 priority 必须是整数",
            {"stage_id": stage_id},
            code="SPEC_STAGE_INVALID",
            http_status=400,
        ) from exc
    return SpecStage(
        stage_id=stage_id,
        name=name,
        role=role,
        deliverable=str(raw.get("deliverable") or "").strip(),
        depends_on=_string_tuple(raw.get("depends_on"), "depends_on"),
        optional=bool(raw.get("optional", False)),
        priority=priority,
        acceptance_criteria=_string_tuple(
            raw.get("acceptance_criteria"), "acceptance_criteria"
        ),
        requirement_ids=_string_tuple(raw.get("requirement_ids"), "requirement_ids"),
        acceptance_ids=_string_tuple(raw.get("acceptance_ids"), "acceptance_ids"),
        test_ids=_string_tuple(raw.get("test_ids"), "test_ids"),
        source_refs=_string_tuple(raw.get("source_refs"), "source_refs"),
        skip_condition=str(raw.get("skip_condition") or "").strip(),
        wbs_id=str(raw.get("wbs_id") or "").strip(),
    )


def parse_confirmed_spec(payload: Mapping[str, Any] | str) -> ConfirmedSpec:
    """把 JSON 字典或字符串解析为 ConfirmedSpec，不合法时抛 SpecInvalidError。"""
    if isinstance(payload, str):
        raw_text = payload
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise SpecInvalidError(
                f"规格 JSON 无法解析：{exc.msg}",
                {"json_error": exc.msg, "position": exc.pos},
                code="SPEC_NOT_JSON",
                http_status=400,
            ) from exc
    else:
        raw_text = json.dumps(payload, ensure_ascii=False)

    if len(raw_text.encode("utf-8")) > MAX_SPEC_BYTES:
        raise SpecInvalidError(
            "规格正文超过 128KB 上限",
            {"limit_bytes": MAX_SPEC_BYTES},
            code="PAYLOAD_TOO_LARGE",
            http_status=413,
        )
    if not isinstance(payload, Mapping):
        raise SpecInvalidError(
            "规格必须是 JSON 对象",
            {},
            code="EMPTY_SPEC",
            http_status=400,
        )

    spec_id = _require_str(payload, "spec_id")
    title = _require_str(payload, "title")
    description = str(payload.get("description") or "").strip()
    if not description and not payload.get("stages"):
        raise SpecInvalidError(
            "规格正文为空",
            {"missing_field": "description"},
            code="EMPTY_SPEC",
            http_status=400,
        )

    stages_raw = payload.get("stages") or ()
    if not isinstance(stages_raw, (list, tuple)):
        raise SpecInvalidError(
            "stages 必须是数组",
            {},
            code="SPEC_STAGE_INVALID",
            http_status=400,
        )
    stages = tuple(_parse_stage(raw, index) for index, raw in enumerate(stages_raw))

    requirements_raw = payload.get("requirements") or ()
    if not isinstance(requirements_raw, (list, tuple)):
        raise SpecInvalidError(
            "requirements 必须是数组",
            {},
            code="SPEC_REQUIREMENT_INVALID",
            http_status=400,
        )
    requirements = tuple(
        _parse_requirement(raw, index) for index, raw in enumerate(requirements_raw)
    )

    context_raw = payload.get("context") or {}
    if not isinstance(context_raw, Mapping):
        raise SpecInvalidError(
            "context 必须是对象",
            {},
            code="EMPTY_SPEC",
            http_status=400,
        )
    context = {str(k): str(v) for k, v in context_raw.items()}

    return ConfirmedSpec(
        spec_id=spec_id,
        title=title,
        description=description,
        stages=stages,
        context=context,
        template_id=str(payload.get("template_id") or "").strip(),
        requirements=requirements,
    )


def spec_to_dict(spec: ConfirmedSpec) -> dict[str, Any]:
    """导出可复现的规格 JSON 结构。"""
    return spec.to_dict()
