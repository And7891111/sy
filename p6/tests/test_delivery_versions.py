"""交付物版本归档与回退的回归测试（不依赖真实模型）。"""
import json

from p6 import delivery_builder as db


def test_build_deliverable_falls_back_to_local_rule(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DELIVERABLES_ROOT", tmp_path)
    monkeypatch.setenv("P6_DEV_AGENT_AVAILABLE", "0")
    trial = {
        "id": "T-LOCAL",
        "version": {"snapshot": {"name": "本地降级示例", "tasks": [
            {"task_id": "DEV-001", "role": "developer", "title": "核心功能",
             "acceptance_criteria": "可新增条目", "requirement_ids": ["REQ-001"]}
        ]}},
        "status": "COMPLETED",
    }
    manifest = db.build_deliverable(trial)
    root = tmp_path / "T-LOCAL"
    assert manifest["mode"] == "local-fallback"
    assert manifest["smoke"]["ok"] is True
    assert "本地规则补跑" in manifest["feedback"]
    assert (root / "app.py").read_text(encoding="utf-8").startswith("import argparse")
    assert "<html" in (root / "index.html").read_text(encoding="utf-8").lower()


def test_local_fallback_supports_upload_requirement(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DELIVERABLES_ROOT", tmp_path)
    monkeypatch.setenv("P6_DEV_AGENT_AVAILABLE", "0")
    trial = {
        "id": "T-UPLOAD",
        "version": {"snapshot": {"name": "图片上传示例", "review_brief": {
            "project_name": "图片上传示例",
            "goal": "用户可上传图片并预览",
            "requirements": [{"requirement_id": "REQ-001", "title": "上传图片",
                              "acceptance_criteria": "上传真实图片后显示缩略图"}],
        }}},
        "status": "COMPLETED",
    }
    manifest = db.build_deliverable(trial)
    root = tmp_path / "T-UPLOAD"
    assert manifest["smoke"]["ok"] is True
    assert 'type="file"' in (root / "index.html").read_text(encoding="utf-8")
    assert "FormData" in (root / "index.html").read_text(encoding="utf-8")


def test_local_fallback_applies_pink_theme_and_two_views(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DELIVERABLES_ROOT", tmp_path)
    monkeypatch.setenv("P6_DEV_AGENT_AVAILABLE", "0")
    trial = {
        "id": "T-PINK",
        "version": {"snapshot": {"name": "粉色界面示例", "review_brief": {
            "project_name": "粉色界面示例",
            "goal": "展示列表",
            "requirements": [{"requirement_id": "REQ-001", "title": "列表展示",
                              "acceptance_criteria": "能看到条目"}],
        }}},
        "status": "COMPLETED",
    }
    manifest = db.build_deliverable(trial, "要粉色主题，有两个界面要有界面跳转")
    html = (tmp_path / "T-PINK" / "index.html").read_text(encoding="utf-8")
    assert "#D81B60" in html
    assert 'id="landing"' in html and 'id="app"' in html
    assert "enterApp" in html and "backLanding" in html
    assert manifest["mode"] == "local-fallback"
    assert "用户意见" in manifest["feedback"]


def _make_deliverable(root, trial_id, marker_text, index_text, app_text):
    d = root / trial_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(marker_text, encoding="utf-8")
    (d / "index.html").write_text(index_text, encoding="utf-8")
    (d / "app.py").write_text(app_text, encoding="utf-8")
    (d / "README.md").write_text("readme", encoding="utf-8")
    return d


def test_delivery_max_tokens_is_configurable(monkeypatch):
    monkeypatch.setenv("P6_DELIVERY_MAX_TOKENS", "16384")
    assert db._delivery_max_tokens() == 16384
    monkeypatch.setenv("P6_DELIVERY_MAX_TOKENS", "bad")
    assert db._delivery_max_tokens() == 32768


def test_list_versions_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DELIVERABLES_ROOT", tmp_path)
    assert db.list_versions("T1") == []


def test_rollback_restores_version_and_archives_current(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DELIVERABLES_ROOT", tmp_path)
    trial = "T1"
    root = _make_deliverable(
        tmp_path, trial,
        json.dumps({"ok": True, "project": "p", "port": 3199, "current_version": "current"}),
        "<html>current</html>", "PORT=3199",
    )
    vdir = root / "versions" / "v1"
    vdir.mkdir(parents=True)
    (vdir / "index.html").write_text("<html>v1</html>", encoding="utf-8")
    (vdir / "app.py").write_text("PORT=3101", encoding="utf-8")
    (vdir / "README.md").write_text("readme-v1", encoding="utf-8")
    (vdir / "manifest.json").write_text(
        json.dumps({"feedback": "做成绿色", "port": 3199}), encoding="utf-8")

    versions = db.list_versions(trial)
    assert [v["version"] for v in versions] == ["v1"]
    assert versions[0]["files_ok"] is True

    result = db.rollback_deliverable(trial, "v1")
    assert (root / "index.html").read_text(encoding="utf-8") == "<html>v1</html>"
    assert result.get("restored_from") == "v1"
    # 回退后当前版本自动归档为 v2，v1 仍在。
    assert {v["version"] for v in db.list_versions(trial)} == {"v1", "v2"}


def test_rollback_rejects_bad_version(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DELIVERABLES_ROOT", tmp_path)
    _make_deliverable(tmp_path, "T2", "{}", "x", "y")
    try:
        db.rollback_deliverable("T2", "bad")
    except ValueError:
        pass
    else:
        raise AssertionError("期望版本格式错误被拒绝")
