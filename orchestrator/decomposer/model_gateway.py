"""模型网关与路由（P2 模型网关适配层）。

路由规则：
- 未配置 API 密钥（构造参数或环境变量 ``LLM_API_KEY``）时，自动切换到
  模拟模式（mock）：用确定性的模板分解代替真实模型调用，输出与输入一一对应，
  同一份规格两次分解结果完全一致（验收标准 1）。
- 配置了密钥时走真实模式（real）：按 ``prompts.md`` 的提示词调用
  OpenAI Chat Completions 兼容协议，要求模型返回 JSON 分解计划。
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Mapping

from orchestrator.decomposer.errors import ProviderError
from orchestrator.decomposer.spec import ConfirmedSpec, SpecStage

# 无阶段规格时使用的默认阶段模板（规格生成模板的内置实例）
DEFAULT_STAGES: tuple[SpecStage, ...] = (
    SpecStage("S-01", "需求分析与范围确认", "pm", "需求说明与验收标准"),
    SpecStage("S-02", "方案设计与任务分解", "architect", "设计说明与任务图"),
    SpecStage("S-03", "编码实现", "developer", "功能代码"),
    SpecStage("S-04", "测试与缺陷修复", "tester", "测试用例与测试报告"),
    SpecStage("S-05", "评审与交付", "reviewer", "评审结论与交付物清单"),
)


@dataclass(frozen=True)
class DecompositionPlan:
    """分解计划：分解器把它映射为契约 TaskGraph。"""

    graph_id: str
    version: str
    tasks: tuple[dict[str, Any], ...]

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any]) -> "DecompositionPlan":
        graph_id = str(payload.get("graph_id") or "").strip()
        version = str(payload.get("version") or "1.0").strip() or "1.0"
        tasks_raw = payload.get("tasks") or ()
        if not graph_id:
            raise ProviderError("分解计划缺少 graph_id", {}, code="PLAN_INVALID")
        if not isinstance(tasks_raw, (list, tuple)):
            raise ProviderError(
                "分解计划的 tasks 必须是数组", {}, code="PLAN_INVALID"
            )
        tasks = tuple(dict(task) for task in tasks_raw)
        return cls(graph_id=graph_id, version=version, tasks=tasks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "graph_id": self.graph_id,
            "version": self.version,
            "tasks": [dict(task) for task in self.tasks],
        }


def mock_plan(spec: ConfirmedSpec) -> DecompositionPlan:
    """确定性模拟分解：同一份规格永远产出同一份计划（纯函数，无随机与时间）。"""
    stages = spec.stages or DEFAULT_STAGES
    stage_to_task = {
        stage.stage_id: f"T-{index:02d}" for index, stage in enumerate(stages, start=1)
    }
    tasks: list[dict[str, Any]] = []
    for index, stage in enumerate(stages, start=1):
        dependencies = [
            stage_to_task[dep]
            for dep in stage.depends_on
            if dep in stage_to_task
        ]
        tasks.append(
            {
                "task_id": f"T-{index:02d}",
                "title": stage.name,
                "role": stage.role,
                "status": "PLANNED",
                "dependencies": dependencies,
                "priority": stage.priority,
                "deliverable": stage.deliverable or f"{stage.name}交付物",
                "acceptance_criteria": list(stage.acceptance_criteria),
                "requirement_ids": list(stage.requirement_ids),
                "acceptance_ids": list(stage.acceptance_ids),
                "test_ids": list(stage.test_ids),
                "source_refs": list(stage.source_refs),
                "skip_condition": stage.skip_condition,
                "wbs_id": stage.wbs_id or stage.stage_id,
                "source_stage_id": stage.stage_id,
            }
        )
    return DecompositionPlan(
        graph_id=f"G-{spec.spec_id}",
        version="1.0",
        tasks=tuple(tasks),
    )


def _build_prompt(spec: ConfirmedSpec) -> tuple[str, str]:
    """按 prompts.md 组装系统与用户提示词。"""
    system_prompt = (
        "你是软件工程工作流的任务分解器。把已确认规格分解为带依赖的任务图，"
        "遵守四条原则：一个任务只对应一个执行角色与一份交付物；判定与建议分离；"
        "循环出口唯一；产物可校验。只输出 JSON，格式为 "
        '{"graph_id": str, "version": str, "tasks": [{"task_id", "title", "role", '
        '"status": "PLANNED", "dependencies": [], "priority": 100, "deliverable", '
        '"acceptance_criteria": [], "requirement_ids": [], "acceptance_ids": [], '
        '"test_ids": [], "source_refs": [], "skip_condition": "", "wbs_id": "", '
        '"source_stage_id": ""}]}，不要输出任何其他文字。'
    )
    stages_text = json.dumps(
        [stage.__dict__ for stage in (spec.stages or DEFAULT_STAGES)],
        ensure_ascii=False,
        default=lambda o: list(o) if isinstance(o, tuple) else o,
    )
    requirements_text = json.dumps(
        [item.to_dict() for item in spec.requirements],
        ensure_ascii=False,
        default=lambda o: list(o) if isinstance(o, tuple) else o,
    )
    user_prompt = (
        f"规格编号：{spec.spec_id}\n"
        f"模板编号：{spec.template_id or '（未指定）'}\n"
        f"规格标题：{spec.title}\n"
        f"规格正文：\n{spec.description or '（见阶段列表）'}\n"
        f"需求基线（必须逐条保留编号与验收编号）：\n{requirements_text}\n"
        f"阶段列表（按此分解，依赖以 stage_id 表示）：\n{stages_text}"
    )
    return system_prompt, user_prompt


def _extract_json(raw: str) -> Mapping[str, Any]:
    """从模型回复中提取 JSON 对象（容忍代码块包裹）。"""
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ProviderError(
            f"模型回复不是合法 JSON：{exc.msg}",
            {"reply_preview": raw[:200]},
            code="PROVIDER_RESPONSE_INVALID",
        ) from exc


def real_plan(
    spec: ConfirmedSpec,
    api_key: str,
    base_url: str,
    model: str,
    timeout_s: int = 30,
) -> DecompositionPlan:
    """真实模式：调用 OpenAI Chat Completions 兼容接口生成分解计划。"""
    system_prompt, user_prompt = _build_prompt(spec)
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise ProviderError(
            f"模型网关返回 HTTP {exc.code}",
            {"status_code": exc.code},
        ) from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ProviderError(
            f"模型网关连接失败：{exc}",
            {},
        ) from exc

    try:
        content = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError(
            "模型网关响应缺少 choices[0].message.content",
            {"body_keys": list(body) if isinstance(body, dict) else []},
        ) from exc
    return DecompositionPlan.from_dict(_extract_json(content))


class ModelGateway:
    """模型网关：按密钥配置自动路由 mock / real。"""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_s: int = 30,
    ) -> None:
        self._api_key = api_key if api_key is not None else os.getenv("LLM_API_KEY")
        self._base_url = base_url or os.getenv(
            "LLM_BASE_URL", "https://api.openai.com/v1"
        )
        self._model = model or os.getenv("LLM_MODEL", "gpt-4o-mini")
        self._timeout_s = timeout_s

    @property
    def mode(self) -> str:
        """当前路由模式：``mock``（无密钥）或 ``real``（有密钥）。"""
        return "real" if self._api_key else "mock"

    def generate_plan(self, spec: ConfirmedSpec) -> DecompositionPlan:
        if self.mode == "mock":
            return mock_plan(spec)
        return real_plan(
            spec,
            api_key=self._api_key,
            base_url=self._base_url,
            model=self._model,
            timeout_s=self._timeout_s,
        )
