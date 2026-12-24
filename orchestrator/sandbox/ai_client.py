"""P4 共用 AI 调用模块：五个角色与 PM 节点共用同一入口。

作业3 要求（P4 第 1 条）：封装现成 AI API，供五个角色和 PM 节点共用；
统一调用参数、超时、错误和返回格式，密钥通过后端环境配置提供。

设计要点：
- 统一参数：``call(role, prompt, system=..., temperature=..., json_mode=...)``，
  角色决定默认 system 提示词、temperature、max_tokens 与超时。
- 统一超时：环境变量 ``LLM_TIMEOUT_S`` 为全局默认值，``LLM_TIMEOUT_<ROLE>``
  可按角色覆盖；单次调用仍可显式传入。
- 统一错误：网关 5xx / 429 / 连接超时 → ``SandboxTimeoutError``（E01，可重试）；
  空回复或响应结构非法 → ``SandboxOutputFormatError``（E04，可重试）；
  其余 4xx（认证、配额）→ ``SandboxError``（不可重试，转人工）。
  调用方不再各自解析响应体，也不会各写一套错误码。
- 统一返回：``AIResponse`` 固定字段，并附带一条 ``AICallRecord``，供尝试台账
  记录耗时、输入输出摘引用与错误。
- 密钥只从后端环境变量读取（``LLM_API_KEY``），不接受业务请求参数传入，
  不写入返回、日志或摘要（``masked()`` 只输出末四位）。
- 无密钥时进入 mock 模式：不发起任何网络请求，返回确定性占位内容，
  让 CI 与本地演示在没有凭据时仍可跑通全链路。
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Protocol

from orchestrator.sandbox.exceptions import (
    SandboxError,
    SandboxOutputFormatError,
    SandboxTimeoutError,
)

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_TIMEOUT_S = 60.0


def _digest(value: str) -> str:
    """输入/输出引用摘要：不落原文，只留可比对指纹。"""
    return f"sha256:{hashlib.sha256(value.encode('utf-8')).hexdigest()[:16]}"


@dataclass(frozen=True)
class RoleProfile:
    """角色调用画像：一个角色一套提示词与默认参数。"""

    role: str
    label: str
    system_prompt: str
    temperature: float = 0.0
    max_tokens: int = 2048
    timeout_s: float = DEFAULT_TIMEOUT_S


# 五个角色 + PM 节点（作业3 分工中的五角色与 PM 汇总节点）
ROLE_PROFILES: dict[str, RoleProfile] = {
    "product": RoleProfile(
        role="product",
        label="产品",
        system_prompt=(
            "你是产品 Agent。围绕目标用户、功能范围、优先级和待澄清问题给出结论，"
            "结论必须能被下游拆成任务，不要输出与决策无关的铺陈。"
        ),
        temperature=0.2,
    ),
    "architect": RoleProfile(
        role="architect",
        label="架构",
        system_prompt=(
            "你是架构 Agent。输出模块、接口、文件范围和依赖关系，"
            "保留需求与验收编号，接口描述必须可执行、可校验。"
        ),
        temperature=0.1,
    ),
    "developer": RoleProfile(
        role="developer",
        label="开发",
        system_prompt=(
            "你是开发 Agent。读取规格与设计后直接产出可执行的代码或补丁，"
            "不输出解释性文字；文件路径必须相对工作区根目录。"
        ),
        temperature=0.0,
        # 整文件 JSON 产出容易超过 2k token 被截断，开发角色单独放宽
        max_tokens=12288,
        timeout_s=180.0,
    ),
    "quality": RoleProfile(
        role="quality",
        label="测试质量",
        system_prompt=(
            "你是测试质量 Agent。给出可验证的验收条件、边界用例与门禁结论，"
            "区分测试规划覆盖与实际验证结果，并引用证据位置。"
        ),
        temperature=0.1,
    ),
    "ux": RoleProfile(
        role="ux",
        label="体验设计",
        system_prompt=(
            "你是体验设计 Agent。输出用户路径、页面状态、交互反馈与异常处理建议，"
            "每条建议要能落到具体页面与状态。"
        ),
        temperature=0.3,
    ),
    "pm": RoleProfile(
        role="pm",
        label="PM 汇总节点",
        system_prompt=(
            "你是 PM 汇总节点。汇总各角色提案与分歧，给出可执行的取舍结论、"
            "待澄清问题和下一步动作，不替其他角色下技术判断。"
        ),
        temperature=0.2,
    ),
}

# 任务图里的角色名（P2 分解结果）到统一调用画像的映射
ROLE_ALIASES: dict[str, str] = {
    "product": "product",
    "analyst": "product",
    "po": "product",
    "architect": "architect",
    "architecture": "architect",
    "developer": "developer",
    "backend": "developer",
    "frontend": "developer",
    "dev": "developer",
    "quality": "quality",
    "tester": "quality",
    "qa": "quality",
    "reviewer": "quality",
    "quality-gate": "quality",
    "ux": "ux",
    "designer": "ux",
    "pm": "pm",
    "manager": "pm",
}

GENERAL_PROFILE = RoleProfile(
    role="general",
    label="通用",
    system_prompt="你是软件工程工作流中的执行 Agent，按输入要求直接给出结论或产物。",
)

# 所有五角色 + PM 节点，供装配侧统一预热/审计
SHARED_ROLES: tuple[str, ...] = ("product", "architect", "developer", "quality", "ux", "pm")


def role_profile(role: str) -> RoleProfile:
    """按角色名（含别名）取调用画像；未知角色回落到通用画像。"""
    key = (role or "").strip().lower()
    canonical = ROLE_ALIASES.get(key, key)
    return ROLE_PROFILES.get(canonical, GENERAL_PROFILE)


def _env_timeout(role: str, env: Mapping[str, str]) -> float | None:
    raw = env.get(f"LLM_TIMEOUT_{role.upper()}")
    if raw is None:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if value > 0 else None


def _env_max_tokens(role: str, env: Mapping[str, str]) -> int | None:
    """单角色 > 全局 > 默认；显式配置优先于角色画像。"""
    for key in (f"LLM_MAX_TOKENS_{role.upper()}", "LLM_MAX_TOKENS"):
        raw = env.get(key)
        if raw is None or not str(raw).strip():
            continue
        try:
            value = int(str(raw))
        except ValueError:
            continue
        if value > 0:
            return value
    return None


def _load_dotenv(path: str | Path = ".env") -> dict[str, str]:
    """读取工作区 `.env`（已被 gitignore）；进程环境变量优先级更高。"""
    target = Path(path)
    if not target.is_file():
        return {}
    values: dict[str, str] = {}
    for raw in target.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key:
            values[key] = value.strip().strip('"').strip("'")
    return values


@dataclass(frozen=True)
class AIConfig:
    """后端环境提供的模型配置；业务请求无法注入密钥。"""

    api_key: str | None = None
    base_url: str = DEFAULT_BASE_URL
    model: str = DEFAULT_MODEL
    timeout_s: float = DEFAULT_TIMEOUT_S
    max_tokens: int = 2048

    @property
    def mode(self) -> str:
        return "real" if self.api_key else "mock"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "AIConfig":
        """从后端环境读取配置。

        优先级：显式传入的映射 > 进程环境变量 > 工作区 ``.env``（已 gitignore）。
        密钥只在这里读一次，之后的调用方拿不到明文。
        """
        if env is None:
            source: dict[str, str] = {**_load_dotenv(), **os.environ}
        else:
            source = dict(env)
        api_key = (source.get("LLM_API_KEY") or "").strip() or None
        try:
            timeout_s = float(source.get("LLM_TIMEOUT_S") or DEFAULT_TIMEOUT_S)
        except ValueError:
            timeout_s = DEFAULT_TIMEOUT_S
        try:
            max_tokens = int(source.get("LLM_MAX_TOKENS") or 2048)
        except ValueError:
            max_tokens = 2048
        return cls(
            api_key=api_key,
            base_url=(source.get("LLM_BASE_URL") or DEFAULT_BASE_URL).strip(),
            model=(source.get("LLM_MODEL") or DEFAULT_MODEL).strip(),
            timeout_s=timeout_s if timeout_s > 0 else DEFAULT_TIMEOUT_S,
            max_tokens=max_tokens if max_tokens > 0 else 2048,
        )

    def timeout_for(self, role: str, env: Mapping[str, str] | None = None) -> float:
        """超时优先级：环境变量按角色覆盖 > 角色画像默认 > 全局默认。"""
        profile = role_profile(role)
        source = os.environ if env is None else env
        override = _env_timeout(profile.role, source)
        if override is not None:
            return override
        if profile.timeout_s != DEFAULT_TIMEOUT_S:
            return profile.timeout_s
        return self.timeout_s

    def masked(self) -> dict[str, Any]:
        """对外可展示的配置摘要：密钥只留末四位。"""
        key = self.api_key or ""
        return {
            "mode": self.mode,
            "base_url": self.base_url,
            "model": self.model,
            "timeout_s": self.timeout_s,
            "api_key_tail": f"***{key[-4:]}" if key else None,
        }


@dataclass(frozen=True)
class AICallRecord:
    """单次模型调用的运行记录（只记事实，不含密钥与全文）。"""

    call_id: str
    role: str
    mode: str
    model: str
    status: str                     # SUCCEEDED / FAILED
    duration_ms: int
    prompt_chars: int
    completion_chars: int
    request_ref: str                # 输入摘要引用
    response_ref: str               # 输出摘要引用
    error_code: str | None = None
    error_message: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "role": self.role,
            "mode": self.mode,
            "model": self.model,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "prompt_chars": self.prompt_chars,
            "completion_chars": self.completion_chars,
            "request_ref": self.request_ref,
            "response_ref": self.response_ref,
            "error_code": self.error_code,
            "error_message": self.error_message,
        }


@dataclass(frozen=True)
class AIResponse:
    """统一返回格式：调用方只依赖这些字段。"""

    call_id: str
    role: str
    mode: str
    model: str
    content: str
    duration_ms: int
    prompt_chars: int
    completion_chars: int
    finish_reason: str
    record: AICallRecord
    usage: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "role": self.role,
            "mode": self.mode,
            "model": self.model,
            "duration_ms": self.duration_ms,
            "prompt_chars": self.prompt_chars,
            "completion_chars": self.completion_chars,
            "finish_reason": self.finish_reason,
            "usage": dict(self.usage),
        }


class ChatTransport(Protocol):
    """HTTP 传输协议：可替换为测试替身，客户端只做协议与错误映射。"""

    def post(
        self,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout_s: float,
    ) -> dict[str, Any]: ...


class UrllibChatTransport:
    """标准库实现，避免为一次 HTTP 调用引入额外依赖。"""

    def post(
        self,
        url: str,
        headers: Mapping[str, str],
        payload: Mapping[str, Any],
        timeout_s: float,
    ) -> dict[str, Any]:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=dict(headers),
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout_s) as response:  # noqa: S310
            return json.loads(response.read().decode("utf-8"))


def _mock_content(role: RoleProfile, prompt: str, json_mode: bool) -> str:
    """确定性 mock 内容：同一输入永远同一输出（纯函数，无时间与随机）。"""
    digest = (_digest(prompt).split(":")[1])[:8]
    if json_mode:
        return json.dumps(
            {
                "role": role.role,
                "mode": "mock",
                "prompt_chars": len(prompt),
                "request_ref": digest,
            },
            ensure_ascii=False,
        )
    return (
        f"[mock:{role.role}] {role.label}角色在无密钥环境下返回占位内容。\n"
        f"输入摘要：{prompt[:60]}（{len(prompt)} 字符，指纹 {digest}）\n"
    )


class AIClient:
    """五角色 + PM 共用模型客户端。"""

    def __init__(
        self,
        config: AIConfig | None = None,
        transport: ChatTransport | None = None,
        env: Mapping[str, str] | None = None,
    ) -> None:
        self._env = (
            {**_load_dotenv(), **os.environ} if env is None else dict(env)
        )
        self.config = config or AIConfig.from_env(self._env)
        self._transport = transport or UrllibChatTransport()
        self._lock = threading.Lock()
        self._counter = 0
        self.calls: list[AICallRecord] = []

    @property
    def mode(self) -> str:
        return self.config.mode

    # ---- 统一入口 ----

    def call(
        self,
        role: str,
        prompt: str,
        *,
        system: str | None = None,
        temperature: float | None = None,
        timeout_s: float | None = None,
        json_mode: bool = False,
        max_tokens: int | None = None,
    ) -> AIResponse:
        """调用一次模型；失败时抛契约内的沙箱异常并留下失败记录。"""
        profile = role_profile(role)
        call_id = self._next_call_id(profile.role)
        system_prompt = system or profile.system_prompt
        effective_timeout = (
            timeout_s
            or _env_timeout(profile.role, self._env)
            or profile.timeout_s
        )
        request_ref = _digest(f"{system_prompt}\n{prompt}")
        started = time.monotonic()

        if self.mode == "mock":
            content = _mock_content(profile, prompt, json_mode)
            return self._succeed(
                call_id=call_id,
                profile=profile,
                content=content,
                started=started,
                request_ref=request_ref,
                prompt_chars=len(prompt),
                finish_reason="mock",
                usage={},
            )

        max_tokens = (
            max_tokens
            or _env_max_tokens(profile.role, self._env)
            or profile.max_tokens
            or self.config.max_tokens
        )
        payload = {
            "model": self.config.model,
            "temperature": (
                profile.temperature if temperature is None else temperature
            ),
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.api_key}",
        }
        url = self.config.base_url.rstrip("/") + "/chat/completions"

        try:
            body = self._transport.post(url, headers, payload, effective_timeout)
        except urllib.error.HTTPError as exc:
            raise self._fail(
                call_id,
                profile,
                started,
                request_ref,
                len(prompt),
                self._http_error(exc),
            ) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise self._fail(
                call_id,
                profile,
                started,
                request_ref,
                len(prompt),
                SandboxTimeoutError(
                    f"模型网关连接失败或超时（{profile.label}）：{exc}", {}
                ),
            ) from exc
        except json.JSONDecodeError as exc:
            raise self._fail(
                call_id,
                profile,
                started,
                request_ref,
                len(prompt),
                SandboxOutputFormatError(
                    "模型网关返回内容不是合法 JSON", {"reason": exc.msg}
                ),
            ) from exc

        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise self._fail(
                call_id,
                profile,
                started,
                request_ref,
                len(prompt),
                SandboxOutputFormatError(
                    "模型响应缺少 choices[0].message.content",
                    {"body_keys": sorted(body) if isinstance(body, dict) else []},
                ),
            ) from exc

        finish_reason = str(
            body.get("choices", [{}])[0].get("finish_reason") or "stop"
        )
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        if finish_reason == "length" and json_mode:
            # 截断的 JSON 一定解析失败，但根因是额度而非格式：单独判出来，
            # 否则会误导成"模型不会写 JSON"。
            raise self._fail(
                call_id,
                profile,
                started,
                request_ref,
                len(prompt),
                SandboxOutputFormatError(
                    f"模型输出达到 max_tokens={max_tokens} 上限被截断，产物不完整",
                    {"finish_reason": finish_reason, "max_tokens": max_tokens},
                ),
            )
        return self._succeed(
            call_id=call_id,
            profile=profile,
            content=str(content),
            started=started,
            request_ref=request_ref,
            prompt_chars=len(prompt),
            finish_reason=finish_reason,
            usage={str(k): int(v) for k, v in usage.items() if isinstance(v, int)},
        )

    def call_json(
        self,
        role: str,
        prompt: str,
        *,
        system: str | None = None,
        timeout_s: float | None = None,
        format_retries: int = 1,
        max_tokens: int | None = None,
    ) -> tuple[AIResponse, Mapping[str, Any]]:
        """要求模型返回 JSON；格式非法按 E04 即时重试一次后仍失败才抛出。

        E04 在本项目契约里属于可重试错误。低温长 JSON 偶发在中间字符断裂，
        重新请求同一 prompt 通常即可恢复；把重试放在客户端，所有调用方一致受益。
        """
        last_exc: Exception | None = None
        last_call_id = ""
        for _ in range(max(0, int(format_retries)) + 1):
            try:
                response = self.call(
                    role,
                    prompt,
                    system=system,
                    timeout_s=timeout_s,
                    json_mode=True,
                    max_tokens=max_tokens,
                )
                last_call_id = response.call_id
                return response, _extract_json(response.content)
            except SandboxOutputFormatError as exc:
                # 格式错误与输出截断都属 E04，可重试；其它错误直接抛出。
                if exc.details.get("finish_reason") == "length":
                    last_exc = exc
                    continue
                raise
            except ValueError as exc:
                last_exc = exc
        assert last_exc is not None
        if isinstance(last_exc, SandboxOutputFormatError):
            raise last_exc
        raise SandboxOutputFormatError(
            f"{role} 角色返回内容不是合法 JSON：{last_exc}",
            {"call_id": last_call_id},
        ) from last_exc

    def record_offline_call(
        self,
        role: str,
        prompt: str,
        content: str,
        duration_ms: int,
        *,
        status: str = "SUCCEEDED",
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> AICallRecord:
        """无密钥的本地生成也写入调用记录，保证台账字段齐全、口径一致。"""
        profile = role_profile(role)
        record = AICallRecord(
            call_id=self._next_call_id(profile.role),
            role=profile.role,
            mode="mock",
            model="local",
            status=status,
            duration_ms=max(duration_ms, 0),
            prompt_chars=len(prompt),
            completion_chars=len(content),
            request_ref=_digest(prompt),
            response_ref=_digest(content),
            error_code=error_code,
            error_message=error_message,
        )
        with self._lock:
            self.calls.append(record)
        return record

    def describe(self) -> dict[str, Any]:
        return {
            **self.config.masked(),
            "roles": list(SHARED_ROLES),
            "calls": len(self.calls),
        }

    # ---- 内部 ----

    def _next_call_id(self, role: str) -> str:
        with self._lock:
            self._counter += 1
            return f"AI-{role}-{self._counter:04d}"

    def _succeed(
        self,
        *,
        call_id: str,
        profile: RoleProfile,
        content: str,
        started: float,
        request_ref: str,
        prompt_chars: int,
        finish_reason: str,
        usage: dict[str, int],
    ) -> AIResponse:
        duration_ms = int((time.monotonic() - started) * 1000)
        if not content.strip():
            raise self._fail(
                call_id,
                profile,
                started,
                request_ref,
                prompt_chars,
                SandboxOutputFormatError(
                    f"{profile.label}角色返回内容为空", {"call_id": call_id}
                ),
            )
        record = AICallRecord(
            call_id=call_id,
            role=profile.role,
            mode=self.mode,
            model=self.config.model if self.mode == "real" else "local",
            status="SUCCEEDED",
            duration_ms=duration_ms,
            prompt_chars=prompt_chars,
            completion_chars=len(content),
            request_ref=request_ref,
            response_ref=_digest(content),
        )
        with self._lock:
            self.calls.append(record)
        return AIResponse(
            call_id=call_id,
            role=profile.role,
            mode=self.mode,
            model=record.model,
            content=content,
            duration_ms=duration_ms,
            prompt_chars=prompt_chars,
            completion_chars=len(content),
            finish_reason=finish_reason,
            record=record,
            usage=usage,
        )

    def _fail(
        self,
        call_id: str,
        profile: RoleProfile,
        started: float,
        request_ref: str,
        prompt_chars: int,
        error: SandboxError,
    ) -> SandboxError:
        duration_ms = int((time.monotonic() - started) * 1000)
        record = AICallRecord(
            call_id=call_id,
            role=profile.role,
            mode=self.mode,
            model=self.config.model if self.mode == "real" else "local",
            status="FAILED",
            duration_ms=duration_ms,
            prompt_chars=prompt_chars,
            completion_chars=0,
            request_ref=request_ref,
            response_ref="",
            error_code=error.code,
            error_message=error.message,
        )
        with self._lock:
            self.calls.append(record)
        error.details.setdefault("call_id", call_id)
        error.details.setdefault("role", profile.role)
        return error

    @staticmethod
    def _http_error(exc: urllib.error.HTTPError) -> SandboxError:
        if exc.code >= 500 or exc.code == 429:
            # 5xx 与限流属临时性故障：按 E01 交给执行器重试
            return SandboxTimeoutError(
                f"模型网关临时不可用（HTTP {exc.code}），稍后可重试",
                {"status_code": exc.code},
            )
        # 其余 4xx（认证失败、配额不足）非临时性：转人工
        return SandboxError(
            f"模型网关拒绝请求（HTTP {exc.code}），请检查后端密钥与配额",
            {"status_code": exc.code},
        )


def _extract_json(raw: str) -> Mapping[str, Any]:
    """从模型回复中提取 JSON 对象（容忍 ```json 围栏）。"""
    import re

    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            text = text[start : end + 1]
    # strict=False：模型在字符串里写裸换行/制表符很常见（代码内容尤其多），
    # 这类控制字符按 JSON 标准非法，但语义明确，宽松解析即可，不必整轮作废。
    parsed = json.loads(text, strict=False)
    if not isinstance(parsed, dict):
        raise ValueError("JSON 顶层必须是对象")
    return parsed


_SHARED_CLIENT: AIClient | None = None
_SHARED_LOCK = threading.Lock()


def shared_client(env: Mapping[str, str] | None = None) -> AIClient:
    """同一进程内五角色与 PM 共用一个客户端（密钥只在后端配置一次）。"""
    global _SHARED_CLIENT
    with _SHARED_LOCK:
        if _SHARED_CLIENT is None:
            _SHARED_CLIENT = AIClient(AIConfig.from_env(env))
        return _SHARED_CLIENT


def reset_shared_client() -> None:
    """测试用：丢弃共享实例，避免跨用例串状态。"""
    global _SHARED_CLIENT
    with _SHARED_LOCK:
        _SHARED_CLIENT = None
