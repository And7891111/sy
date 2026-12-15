"""P4 沙箱 LLM 任务处理器：调用大模型生成真实产物（skeleton.md 7.2 任务 C）。

复用 P2 的网关约定（orchestrator/decomposer/model_gateway.py）：
- 同一组环境变量：``LLM_API_KEY`` / ``LLM_BASE_URL`` / ``LLM_MODEL``；
- 无密钥 → mock 模式：确定性本地生成（同一任务两次产物完全一致，纯函数）；
- 有密钥 → real 模式：OpenAI Chat Completions 兼容协议。

异常映射（docs/error_memory_contract.md 冻结错误码）：
- 连接失败 / HTTP 5xx / 超时          → SandboxTimeoutError（E01，可重试 ≤2 次）
- 模型回复为空 / 解析不出内容         → SandboxOutputFormatError（E04，可重试 ≤2 次）
- 产物中命中高危安全模式             → SandboxSecurityError（E05，阻断转人工）
- 网关拒绝请求（认证/配额，4xx）      → INTERNAL_ERROR（fatal，转人工）

安全扫描为演示级关键词匹配；正式的安全评审属于 P3 评审节点职责。
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Protocol

from orchestrator.core.task_graph import TaskNode
from orchestrator.sandbox.exceptions import (
    SandboxError,
    SandboxOutputFormatError,
    SandboxSecurityError,
    SandboxTimeoutError,
)

# 角色 → 产物分类（任务 C：代码/文档/测试分类落盘）
DOC_ROLES = {"pm", "architect", "reviewer", "analyst"}
TEST_ROLES = {"tester", "qa"}


def _category_and_filename(task: TaskNode) -> tuple[str, str]:
    """按角色把产物归类到 code / docs / tests 目录，返回 (分类, 文件名)。"""
    role = task.role.strip().lower()
    if role in DOC_ROLES:
        return "docs", f"{task.task_id}.md"
    if role in TEST_ROLES:
        return "tests", f"{task.task_id}_test.py"
    if role == "frontend":
        return "code", f"{task.task_id}.js"
    return "code", f"{task.task_id}.py"


# 演示级高危安全模式（E05）：命中即阻断，不降级不放行
_SECURITY_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"sk-[A-Za-z0-9]{16,}"), "hardcoded_api_key"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "hardcoded_private_key"),
    (
        re.compile(
            r"(?i)\b(api_key|secret|password)\b\s*[=:]\s*[\"'][^\"']{8,}[\"']"
        ),
        "hardcoded_secret",
    ),
    (re.compile(r"\brm\s+-rf\s+/(?:\s|$)"), "dangerous_command"),
)


def scan_security(content: str) -> str | None:
    """返回命中的漏洞类型；未命中返回 None。"""
    for pattern, vuln_type in _SECURITY_PATTERNS:
        if pattern.search(content):
            return vuln_type
    return None


class ArtifactGateway(Protocol):
    """产物生成网关协议：LLMHandler 只依赖此协议，便于测试注入替身。"""

    mode: str  # "mock" / "real"

    def complete(self, system_prompt: str, user_prompt: str) -> str: ...


def _build_artifact_prompt(task: TaskNode) -> tuple[str, str]:
    """组装产物生成提示词（system + user）。"""
    system_prompt = (
        "你是软件工程工作流沙箱中的执行智能体。根据任务信息直接产出最终交付物"
        "内容（文档 / 代码 / 测试），不要输出解释性文字、不要输出 JSON 包装，"
        "只输出产物本身的完整内容。"
    )
    dependencies = ", ".join(task.dependencies) or "（无）"
    user_prompt = (
        f"任务编号：{task.task_id}\n"
        f"任务标题：{task.title}\n"
        f"执行角色：{task.role}\n"
        f"交付物要求：{task.deliverable or '（未指定，按角色惯例产出）'}\n"
        f"依赖任务：{dependencies}\n"
        "请产出该任务的交付物内容。"
    )
    return system_prompt, user_prompt


def mock_artifact(task: TaskNode) -> str:
    """确定性模拟产物：同一任务永远产出同一内容（纯函数，无时间/随机）。"""
    category, _ = _category_and_filename(task)
    deps = ", ".join(task.dependencies) or "无"
    deliverable = task.deliverable or "按角色惯例产出"
    if category == "docs":
        return (
            f"# {task.title}\n\n"
            f"## 任务信息\n\n- 任务编号：{task.task_id}\n- 执行角色：{task.role}\n"
            f"- 交付物要求：{deliverable}\n- 依赖任务：{deps}\n\n"
            "## 方案说明\n\n"
            f"本任务（{task.task_id}）由架构/管理角色产出说明文档，明确输入、"
            "输出与验收条件，供下游任务执行时引用。\n"
        )
    if category == "tests":
        return (
            f'"""任务 {task.task_id}（{task.title}）的测试骨架。\n\n'
            f"依赖任务：{deps}。交付物要求：{deliverable}。\n"
            '"""\n\n\n'
            f"def test_{task.task_id.lower().replace('-', '_')}_baseline():\n"
            f'    """基线断言：任务 {task.task_id} 产物存在且可校验。"""\n'
            f"    assert {task.task_id!r}  # 占位断言，接入真实实现后替换\n"
        )
    if task.role.strip().lower() == "frontend":
        return (
            f"// 任务 {task.task_id}（{task.title}）前端占位实现\n"
            f"// 交付物要求：{deliverable}\n"
            "export function render(container) {\n"
            "  container.textContent = 'placeholder';\n"
            "}\n"
        )
    return (
        f'"""任务 {task.task_id}（{task.title}）的实现骨架。\n\n'
        f"执行角色：{task.role}；交付物要求：{deliverable}；依赖任务：{deps}。\n"
        '"""\n\n\n'
        f"def run(task_id: str = {task.task_id!r}) -> str:\n"
        f'    """占位实现：接入真实逻辑后替换。"""\n'
        f'    return f"done: {{task_id}}"\n'
    )


def _read_config(
    api_key: str | None,
    base_url: str | None,
    model: str | None,
) -> tuple[str | None, str, str]:
    return (
        api_key if api_key is not None else os.getenv("LLM_API_KEY"),
        base_url or os.getenv("LLM_BASE_URL", "https://open.bigmodel.cn/api/paas/v4"),
        model or os.getenv("LLM_MODEL", "glm-4.5-flash"),
    )


class OpenAICompatGateway:
    """按密钥配置自动路由 mock / real 的产物生成网关（对齐 P2 约定）。"""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_s: int = 300,
    ) -> None:
        self._api_key, self._base_url, self._model = _read_config(
            api_key, base_url, model
        )
        self._timeout_s = timeout_s

    @property
    def mode(self) -> str:
        return "real" if self._api_key else "mock"

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        if self.mode == "mock":
            # mock 网关不做内容生成（内容由 mock_artifact 纯函数产出），
            # 仅保证协议可用；此分支不会被 LLMHandler 走到。
            raise SandboxError("mock 网关不提供 complete 内容")
        return self._complete_real(system_prompt, user_prompt)

    def _complete_real(self, system_prompt: str, user_prompt: str) -> str:
        payload = {
            "model": self._model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        request = urllib.request.Request(
            self._base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout_s) as response:
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code >= 500 or exc.code == 429:
                # 5xx 与 429（限流/访问量过大）属临时性故障，按 E01 可重试
                raise SandboxTimeoutError(
                    f"模型网关临时不可用（HTTP {exc.code}），稍后可重试",
                    {"status_code": exc.code},
                ) from exc
            # 其余 4xx（认证失败/配额不足）非临时性，转人工处理
            raise SandboxError(
                f"模型网关拒绝请求（HTTP {exc.code}），请检查密钥与配额",
                {"status_code": exc.code},
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise SandboxTimeoutError(
                f"模型网关连接失败或超时：{exc}",
                {},
            ) from exc

        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise SandboxOutputFormatError(
                "模型响应缺少 choices[0].message.content",
                {"body_keys": list(body) if isinstance(body, dict) else []},
            ) from exc
        return str(content)


class LLMHandler:
    """P4 大模型任务处理器：生成真实产物并按分类落盘。

    用法：
    - 默认无密钥跑 mock 模式（确定性产物，演示/CI 随处可跑）；
    - 配置 ``LLM_API_KEY`` 等环境变量后自动切 real 模式；
    - 测试可注入自定义 gateway（实现 ArtifactGateway 协议）。
    """

    def __init__(
        self,
        base_dir: str = "artifacts",
        gateway: ArtifactGateway | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_s: int = 300,
    ) -> None:
        self.base_dir = base_dir
        self._gateway = gateway or OpenAICompatGateway(
            api_key=api_key,
            base_url=base_url,
            model=model,
            timeout_s=timeout_s,
        )

    @property
    def generator_mode(self) -> str:
        return self._gateway.mode

    def execute(self, task: TaskNode, attempt_no: int) -> dict[str, Any]:
        if self._gateway.mode == "mock":
            content = mock_artifact(task)
        else:
            system_prompt, user_prompt = _build_artifact_prompt(task)
            content = self._gateway.complete(system_prompt, user_prompt)

        content = content.strip()
        if not content:
            # 空产物不算成功：按 E04 产物格式非法处理（agent-policy 补充口径 2）
            raise SandboxOutputFormatError(
                f"任务 {task.task_id} 产出内容为空",
                {"task_id": task.task_id, "attempt_no": attempt_no},
            )

        vuln_type = scan_security(content)
        if vuln_type is not None:
            # E05：不降级、不放行，阻断转人工
            raise SandboxSecurityError(
                f"任务 {task.task_id} 产物命中高危安全模式：{vuln_type}",
                {"task_id": task.task_id, "vuln_type": vuln_type},
            )

        category, filename = _category_and_filename(task)
        target_dir = f"{self.base_dir}/{category}"
        os.makedirs(target_dir, exist_ok=True)
        artifact_path = f"{target_dir}/{filename}"
        with open(artifact_path, "w", encoding="utf-8") as handle:
            handle.write(content + "\n")

        return {
            "task_id": task.task_id,
            "artifact": artifact_path,
            "category": category,
            "generator": self._gateway.mode,
            "bytes": len(content.encode("utf-8")),
        }
