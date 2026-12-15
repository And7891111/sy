"""自然语言需求解析的单元测试：不依赖真实模型。"""
from types import SimpleNamespace

import pytest

from p6 import intake_parser


class FakeClient:
    mode = "real"
    config = SimpleNamespace(model="fake-model")

    def __init__(self, payload):
        self.payload = payload

    def call_json(self, role, prompt, **kwargs):
        assert role == "product"
        assert "整理" in prompt
        return SimpleNamespace(call_id="AI-product-test"), self.payload


def test_parse_brief_maps_model_output_to_intake_raw():
    payload = {
        "name": "会议预约系统",
        "goal": "让员工预约会议室并查询空闲时段",
        "users": "员工、管理员",
        "constraints": "只用测试数据；不做真实支付",
        "template": "TPL-CONTENT-COMMUNITY-WORKFLOW",
        "features": [
            {"name": "会议室查询", "acceptance": "按日期查询返回空闲会议室列表"},
            {"name": "预约提交", "acceptance": "同一时段重复预约时拒绝并提示冲突"},
        ],
    }
    result = intake_parser.parse_brief("一段足够长的需求描述……" * 3,
                                       client_factory=lambda: FakeClient(payload))
    assert result["ok"] is True
    raw = result["raw"]
    assert raw["name"] == "会议预约系统"
    assert raw["template"] == "TPL-CONTENT-COMMUNITY-WORKFLOW"
    assert len(raw["features"]) == 2
    assert raw["features"][1]["acceptance"].startswith("同一时段重复预约")


def test_parse_brief_falls_back_to_default_template_and_drops_empty_features():
    payload = {
        "name": "示例",
        "goal": "目标",
        "features": [
            {"name": "", "acceptance": "无名称不应保留"},
            {"name": "有效功能", "acceptance": "点击后显示结果"},
        ],
        "template": "NOT-A-TEMPLATE",
    }
    result = intake_parser.parse_brief("需求描述足够长，可以进行解析测试。" * 2,
                                       client_factory=lambda: FakeClient(payload))
    raw = result["raw"]
    assert raw["template"] == "TPL-SE-WORKFLOW"
    assert raw["features"] == [{"name": "有效功能", "acceptance": "点击后显示结果"}]


def test_parse_brief_rejects_short_input_and_missing_features():
    with pytest.raises(ValueError, match="太短"):
        intake_parser.parse_brief("太短", client_factory=lambda: FakeClient({}))
    with pytest.raises(ValueError, match="可验收"):
        intake_parser.parse_brief("这是一段足够长但没有功能描述的需求内容。" * 2,
                                  client_factory=lambda: FakeClient({"features": []}))
