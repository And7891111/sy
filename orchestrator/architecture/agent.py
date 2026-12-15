"""Deterministic baseline Architecture Agent with an injectable design hook."""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from typing import TypeAlias

from orchestrator.architecture.models import (
    AcceptanceMapping,
    ConfirmedPrd,
    DesignInterface,
    DesignModule,
    DesignSpec,
    DesignStatus,
)

DesignBundle: TypeAlias = tuple[
    tuple[DesignModule, ...],
    tuple[DesignInterface, ...],
    tuple[AcceptanceMapping, ...],
]
DesignHook: TypeAlias = Callable[
    [ConfirmedPrd, tuple[str, ...]],
    DesignBundle,
]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug(value: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return normalized or "requirement"


class ArchitectureAgent:
    """Turn a confirmed PRD into a traceable Design Spec.

    The default implementation is deterministic and needs no API key. A caller
    can inject a model-backed ``design_hook`` with the same contract without
    changing the review, confirmation, or handoff logic.
    """

    def __init__(self, design_hook: DesignHook | None = None) -> None:
        self._design_hook = design_hook

    def create_design(
        self,
        prd: ConfirmedPrd,
        *,
        revision_no: int = 1,
        change_notes: tuple[str, ...] = (),
        acceptance_overrides: Mapping[str, tuple[str, ...] | None] | None = None,
    ) -> DesignSpec:
        modules: list[DesignModule] = []
        interfaces: list[DesignInterface] = []
        mappings: list[AcceptanceMapping] = []
        previous_modules: list[str] = []

        for index, requirement in enumerate(prd.requirements, start=1):
            slug = _slug(requirement.requirement_id)
            module_id = f"MOD-{slug.upper()}"
            interface_id = f"API-{slug.upper()}"
            file_scope = (f"orchestrator/features/{slug.replace('-', '_')}.py",)
            modules.append(
                DesignModule(
                    module_id=module_id,
                    name=requirement.title,
                    responsibility=requirement.description or requirement.title,
                    file_scope=file_scope,
                    depends_on=tuple(previous_modules[-1:]),
                )
            )
            interfaces.append(
                DesignInterface(
                    interface_id=interface_id,
                    name=f"{requirement.title}接口",
                    module_id=module_id,
                    contract=f"request/response JSON for {requirement.requirement_id}",
                    depends_on=tuple(previous_modules[-1:]),
                )
            )
            for acceptance_id in requirement.acceptance_ids:
                override = (
                    acceptance_overrides.get(acceptance_id)
                    if acceptance_overrides is not None
                    else ()
                )
                if override is None:
                    continue
                mapping_modules = override or (module_id,)
                mappings.append(
                    AcceptanceMapping(
                        requirement_id=requirement.requirement_id,
                        acceptance_id=acceptance_id,
                        module_ids=tuple(mapping_modules),
                        interface_ids=(interface_id,),
                        evidence=(
                            f"test://{requirement.requirement_id}/{acceptance_id}"
                        ),
                    )
                )
            previous_modules.append(module_id)

        bundle = (tuple(modules), tuple(interfaces), tuple(mappings))
        if self._design_hook is not None:
            bundle = self._design_hook(prd, change_notes)
        modules, interfaces, mappings = bundle

        return DesignSpec(
            design_id=f"DS-{prd.prd_id}",
            prd_id=prd.prd_id,
            prd_version=prd.version,
            revision_no=revision_no,
            version=f"{prd.version}-r{revision_no}",
            title=f"{prd.title} Design Spec",
            status=DesignStatus.DRAFT,
            modules=modules,
            interfaces=interfaces,
            acceptance_mappings=mappings,
            change_notes=change_notes,
            created_at=_now(),
        )
