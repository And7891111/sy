"""P4 共用 AI 调用模块测试：统一参数、超时、错误映射与密钥保护。"""

from __future__ import annotations

import json
import urllib.error

import pytest

from orchestrator.sandbox.ai_client import (
    AIClient,
    AIConfig,
    SHARED_ROLES,
    reset_shared_client,
    role_profile,
    shared_client,
)
from orchestrator.sandbox.exceptions import (
    SandboxError,
    SandboxOutputFormatError,
    SandboxTimeoutError,
)


class _Transport:
    """可编程传输替身：按需返回响应体或抛网络错误。"""

    def __init__(self, *, body=None, error=None):
        self.body = body
        self.error = error
        self.calls: list[tuple[str, dict, float]] = []

    def post(self, url, headers, payload, timeout_s):
        self.calls.append((url, dict(headers), timeout_s, dict(payload)))
        if self.error is not None:
            raise self.error
        return self.body


def _client(body=None, error=None, **config):
    cfg = AIConfig(api_key="sk-test-key-1234", **config)
    return AIClient(cfg, transport=_Transport(body=body, error=error), env={})


def test_config_reads_backend_env_and_masks_secret():
    config = AIConfig.from_env(
        {
            "LLM_API_KEY": "sk-secret-abcd",
            "LLM_BASE_URL": "https://api.deepseek.com/v1",
            "LLM_MODEL": "deepseek-chat",
            "LLM_TIMEOUT_S": "45",
        }
    )

    assert config.mode == "real"
    assert config.base_url == "https://api.deepseek.com/v1"
    assert config.timeout_s == 45.0
    masked = config.masked()
    assert masked["api_key_tail"] == "***abcd"
    assert "sk-secret-abcd" not in json.dumps(masked)


def test_no_key_routes_to_deterministic_mock():
    config = AIConfig.from_env({})
    first = AIClient(config, env={}).call("architect", "同一段输入")
    second = AIClient(config, env={}).call("architect", "同一段输入")

    assert first.mode == "mock"
    assert first.content == second.content
    assert first.record.status == "SUCCEEDED"
    assert first.record.request_ref.startswith("sha256:")


def test_timeout_can_be_overridden_per_role():
    config = AIConfig(api_key="k", timeout_s=30.0)
    env = {"LLM_TIMEOUT_DEVELOPER": "600"}

    assert config.timeout_for("developer", env) == 600.0
    assert config.timeout_for("product", env) == 30.0
    # 开发角色画像自带较长超时，未被覆盖时用画像默认值
    assert AIConfig(api_key="k", timeout_s=30.0).timeout_for("developer", {}) == 180.0


def test_gateway_5xx_is_retryable_timeout_and_recorded():
    client = _client(error=urllib.error.HTTPError("http://x", 503, "boom", None, None))

    with pytest.raises(SandboxTimeoutError) as excinfo:
        client.call("developer", "写代码")

    assert excinfo.value.code == "AGENT_TIMEOUT"
    assert excinfo.value.rerunnable is True
    assert client.calls[-1].status == "FAILED"
    assert client.calls[-1].error_code == "AGENT_TIMEOUT"


def test_gateway_4xx_is_not_retryable():
    client = _client(error=urllib.error.HTTPError("http://x", 401, "auth", None, None))

    with pytest.raises(SandboxError) as excinfo:
        client.call("quality", "评审")

    assert excinfo.value.code == "INTERNAL_ERROR"
    assert excinfo.value.rerunnable is False


def test_empty_completion_maps_to_output_format_error():
    client = _client(body={"choices": [{"message": {"content": "   "}}]})

    with pytest.raises(SandboxOutputFormatError) as excinfo:
        client.call("ux", "设计路径")

    assert excinfo.value.code == "AGENT_OUTPUT_FORMAT_INVALID"
    assert client.calls[-1].status == "FAILED"


def test_unified_response_has_call_identity_and_timing():
    client = _client(
        body={
            "choices": [{"message": {"content": "产物"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3},
        }
    )

    response = client.call("developer", "写一个函数")

    assert response.call_id.startswith("AI-developer-")
    assert response.mode == "real"
    assert response.finish_reason == "stop"
    assert response.usage["prompt_tokens"] == 12
    assert response.record.duration_ms >= 0
    assert client.calls[-1].call_id == response.call_id


def test_shared_client_covers_five_roles_and_pm():
    reset_shared_client()
    first = shared_client(env={})
    second = shared_client(env={})

    assert first is second
    assert set(SHARED_ROLES) == {"product", "architect", "developer", "quality", "ux", "pm"}
    # 任务图里的角色别名收敛到统一画像
    assert role_profile("backend").role == "developer"
    assert role_profile("tester").role == "quality"
    assert role_profile("unknown-role").role == "general"


def test_truncated_json_output_is_reported_as_truncation_not_bad_json():
    body = {
        "choices": [
            {"message": {"content": '{"files":[{"path":"app/x.py"'}, "finish_reason": "length"}
        ],
        "usage": {"total_tokens": 10},
    }
    client = _client(body, max_tokens=64)

    with pytest.raises(SandboxOutputFormatError) as excinfo:
        client.call_json("developer", "产出代码")

    assert "max_tokens" in excinfo.value.message
    assert excinfo.value.details["finish_reason"] == "length"
    assert client.calls[-1].status == "FAILED"


def test_control_characters_inside_json_strings_are_tolerated():
    # 模型常把代码里的换行原样写进字符串，严格模式会判非法
    content = '{"files":[{"path":"app/x.py","content":"line1\nline2\tend"}]}'
    body = {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {},
    }
    client = _client(body)

    _, payload = client.call_json("developer", "产出代码")

    assert payload["files"][0]["path"] == "app/x.py"


def test_max_tokens_can_be_overridden_by_backend_env():
    body = {
        "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
        "usage": {},
    }
    config = AIConfig(api_key="sk-test-key-1234")
    transport = _Transport(body=body)
    client = AIClient(
        config, transport=transport, env={"LLM_MAX_TOKENS_DEVELOPER": "6144"}
    )

    client.call_json("developer", "产出代码")

    assert transport.calls[-1][3]["max_tokens"] == 6144
    # 其他角色不受开发者覆盖影响
    client.call_json("product", "给结论")
    assert transport.calls[-1][3]["max_tokens"] == role_profile("product").max_tokens


def test_call_json_explicit_max_tokens_overrides_role_default():
    body = {
        "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
        "usage": {},
    }
    client = _client(body)

    client.call_json("developer", "产出代码", max_tokens=32768)

    assert client._transport.calls[-1][3]["max_tokens"] == 32768


def test_call_json_retries_format_error_once():
    """E04 属可重试错误：格式断裂时重试一次，成功后不再请求。"""
    bodies = [
        {"choices": [{"message": {"content": '{"files":[{"path"'},
                      "finish_reason": "stop"}], "usage": {}},
        {"choices": [{"message": {"content": '{"files":[{"path":"app/x.py"}]}'},
                      "finish_reason": "stop"}], "usage": {}},
    ]

    class _SequenceTransport:
        def __init__(self):
            self.calls = []

        def post(self, url, headers, payload, timeout_s):
            self.calls.append((url, dict(payload)))
            return bodies[min(len(self.calls) - 1, len(bodies) - 1)]

    transport = _SequenceTransport()
    client = AIClient(AIConfig(api_key="sk-test-key-1234"),
                      transport=transport, env={})

    response, payload = client.call_json("developer", "产出代码")

    assert payload["files"][0]["path"] == "app/x.py"
    assert len(transport.calls) == 2
    assert response.call_id.startswith("AI-developer-")


def test_call_json_gives_up_after_one_format_retry():
    body = {"choices": [{"message": {"content": '{"broken"'},
                         "finish_reason": "stop"}], "usage": {}}
    client = _client(body)

    with pytest.raises(SandboxOutputFormatError):
        client.call_json("developer", "产出代码")

    assert len(client._transport.calls) == 2
