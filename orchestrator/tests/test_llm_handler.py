"""P4 LLMHandler 测试：mock 确定性、异常映射（E01/E04/E05）、执行器集成。

真实模型调用不联网测试：通过注入 FakeGateway 替身覆盖 real 模式的各条分支。
"""

from __future__ import annotations

import json
import urllib.error

import pytest

from orchestrator.core.task_graph import TaskNode, TaskStatus
from orchestrator.sandbox.exceptions import (
    SandboxOutputFormatError,
    SandboxSecurityError,
    SandboxTimeoutError,
)
from orchestrator.sandbox.executor import SandboxExecutor
from orchestrator.sandbox.llm_handler import (
    LLMHandler,
    OpenAICompatGateway,
    _build_artifact_prompt,
    mock_artifact,
    scan_security,
)


def make_task(task_id="T-01", role="backend", deliverable="功能代码", dependencies=()) -> TaskNode:
    return TaskNode(
        task_id=task_id,
        title="Implement API",
        role=role,
        status=TaskStatus.READY,
        dependencies=tuple(dependencies),
        deliverable=deliverable,
    )


class FakeGateway:
    """real 模式替身：可脚本化返回内容或抛异常。"""

    def __init__(self, content: str | None = None, exc: Exception | None = None):
        self.content = content
        self.exc = exc
        self.prompts: list[tuple[str, str]] = []

    @property
    def mode(self) -> str:
        return "real"

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.prompts.append((system_prompt, user_prompt))
        if self.exc is not None:
            raise self.exc
        return self.content or ""


# ---- mock 模式（无密钥默认路径）----

def test_mock_mode_deterministic(tmp_path):
    handler = LLMHandler(base_dir=str(tmp_path))
    assert handler.generator_mode == "mock"

    outcome1 = handler.execute(make_task(), 1)
    outcome2 = handler.execute(make_task(), 1)

    assert outcome1["generator"] == "mock"
    assert outcome1["artifact"] == outcome2["artifact"]
    with open(outcome1["artifact"], encoding="utf-8") as handle:
        first = handle.read()
    with open(outcome2["artifact"], encoding="utf-8") as handle:
        second = handle.read()
    assert first == second  # 同一任务两次产物完全一致
    assert "Implement API" in first


def test_mock_mode_category_by_role(tmp_path):
    handler = LLMHandler(base_dir=str(tmp_path))

    code = handler.execute(make_task(task_id="T-10", role="backend"), 1)
    docs = handler.execute(make_task(task_id="T-11", role="architect"), 1)
    tests = handler.execute(make_task(task_id="T-12", role="tester"), 1)
    front = handler.execute(make_task(task_id="T-13", role="frontend"), 1)

    assert code["category"] == "code"
    assert docs["category"] == "docs"
    assert tests["category"] == "tests"
    assert front["category"] == "code"


def test_mock_artifact_pure_function():
    task = make_task()
    assert mock_artifact(task) == mock_artifact(task)


# ---- real 模式异常映射（注入替身，不联网）----

def test_real_mode_blank_content_raises_e04(tmp_path):
    handler = LLMHandler(base_dir=str(tmp_path), gateway=FakeGateway(content="   "))
    with pytest.raises(SandboxOutputFormatError):
        handler.execute(make_task(), 1)


def test_real_mode_prompts_contain_task_info(tmp_path):
    gateway = FakeGateway(content="# doc")
    handler = LLMHandler(base_dir=str(tmp_path), gateway=gateway)
    handler.execute(make_task(deliverable="API 契约文档"), 1)

    system_prompt, user_prompt = gateway.prompts[0]
    assert "执行智能体" in system_prompt
    assert "Implement API" in user_prompt
    assert "API 契约文档" in user_prompt


def test_real_mode_gateway_timeout_maps_to_e01(tmp_path):
    handler = LLMHandler(
        base_dir=str(tmp_path),
        gateway=FakeGateway(exc=SandboxTimeoutError("网关超时")),
    )
    with pytest.raises(SandboxTimeoutError):
        handler.execute(make_task(), 1)


def test_real_mode_security_content_maps_to_e05(tmp_path):
    handler = LLMHandler(
        base_dir=str(tmp_path),
        gateway=FakeGateway(content="config = {'api_key': 'sk-abcdefghijklmnop1234'}"),
    )
    with pytest.raises(SandboxSecurityError):
        handler.execute(make_task(), 1)


# ---- 纯函数单元 ----

def test_scan_security_patterns():
    assert scan_security("normal text") is None
    assert scan_security("key = 'sk-abcdefghijklmnopqrstuvwxyz'") is not None
    assert scan_security("-----BEGIN RSA PRIVATE KEY-----") is not None
    assert scan_security("password = 'supersecret123'") is not None
    assert scan_security("rm -rf / ") is not None
    # 安全：变量赋值不是硬编码密钥
    assert scan_security("api_key = os.getenv('LLM_API_KEY')") is None


def test_build_artifact_prompt_fields():
    task = make_task(dependencies=("T-00",))
    system_prompt, user_prompt = _build_artifact_prompt(task)
    assert "T-01" in user_prompt
    assert "T-00" in user_prompt
    assert "功能代码" in user_prompt


# ---- OpenAICompatGateway 响应解析（用 mock 请求对象离线验证）----

class _FakeHTTPError(urllib.error.HTTPError):
    def __init__(self, code: int) -> None:
        super().__init__("http://test", code, "err", hdrs=None, fp=None)


def test_gateway_http_5xx_maps_to_e01():
    gateway = OpenAICompatGateway(api_key="k", base_url="http://test/v1")
    import orchestrator.sandbox.llm_handler as mod

    def _raise_503(request, timeout=None):
        raise _FakeHTTPError(503)

    original_urlopen = mod.urllib.request.urlopen
    mod.urllib.request.urlopen = _raise_503
    try:
        with pytest.raises(SandboxTimeoutError):
            gateway.complete("s", "u")
    finally:
        mod.urllib.request.urlopen = original_urlopen


def test_gateway_http_429_maps_to_e01():
    """429 限流属临时性故障，应按 E01 可重试处理而非转人工。"""
    gateway = OpenAICompatGateway(api_key="k", base_url="http://test/v1")
    import orchestrator.sandbox.llm_handler as mod

    def _raise_429(request, timeout=None):
        raise _FakeHTTPError(429)

    original_urlopen = mod.urllib.request.urlopen
    mod.urllib.request.urlopen = _raise_429
    try:
        with pytest.raises(SandboxTimeoutError):
            gateway.complete("s", "u")
    finally:
        mod.urllib.request.urlopen = original_urlopen


def test_gateway_http_4xx_maps_to_internal():
    gateway = OpenAICompatGateway(api_key="k", base_url="http://test/v1")
    import orchestrator.sandbox.llm_handler as mod
    from orchestrator.sandbox.exceptions import SandboxError

    def _raise_401(request, timeout=None):
        raise _FakeHTTPError(401)

    original_urlopen = mod.urllib.request.urlopen
    mod.urllib.request.urlopen = _raise_401
    try:
        with pytest.raises(SandboxError) as exc_info:
            gateway.complete("s", "u")
        assert exc_info.value.code == "INTERNAL_ERROR"
    finally:
        mod.urllib.request.urlopen = original_urlopen


def test_gateway_bad_response_maps_to_e04():
    gateway = OpenAICompatGateway(api_key="k", base_url="http://test/v1")
    import orchestrator.sandbox.llm_handler as mod

    class _FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"object": "chat"}).encode("utf-8")

    def _fake_response(request, timeout=None):
        return _FakeResponse()

    original_urlopen = mod.urllib.request.urlopen
    mod.urllib.request.urlopen = _fake_response
    try:
        with pytest.raises(SandboxOutputFormatError):
            gateway.complete("s", "u")
    finally:
        mod.urllib.request.urlopen = original_urlopen


# ---- 与执行器集成：真实走一遍 mock 产物落盘 ----

def test_executor_with_llm_handler_mock(tmp_path):
    task = make_task(role="architect", deliverable="设计说明")
    from orchestrator.core.events import EventJournal
    from orchestrator.core.run_records import RunRecorder
    from orchestrator.error_memory.error_memory import ExecutionSnapshot

    recorder = RunRecorder(EventJournal())
    recorder.start_run("R-LLM", "G-LLM", "1.0")
    snap = ExecutionSnapshot(snapshot_id="s", spec_raw="t", workflow_input=None)
    executor = SandboxExecutor(
        recorder=recorder,
        handler=LLMHandler(base_dir=str(tmp_path)),
        snapshot=snap,
    )

    outcome = executor.run_task("R-LLM", task)

    assert outcome.status == "REVIEW"
    assert outcome.attempts == 1
    assert snap.attempts[0].outcome == "success"
    assert (tmp_path / "docs" / "T-01.md").exists()
