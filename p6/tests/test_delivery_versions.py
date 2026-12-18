"""交付物版本归档与回退的回归测试（不依赖真实模型）。"""
import json

from p6 import delivery_builder as db


def _make_deliverable(root, trial_id, marker_text, index_text, app_text):
    d = root / trial_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "manifest.json").write_text(marker_text, encoding="utf-8")
    (d / "index.html").write_text(index_text, encoding="utf-8")
    (d / "app.py").write_text(app_text, encoding="utf-8")
    (d / "README.md").write_text("readme", encoding="utf-8")
    return d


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
