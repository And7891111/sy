"""交付应用运行状态识别的回归测试。"""
import json
import os

from p6 import delivery_runner as dr


def _make_root(tmp_path, *, pid=None, port=3124):
    root = tmp_path / "T1"
    root.mkdir()
    (root / "app.py").write_text("", encoding="utf-8")
    (root / "manifest.json").write_text(
        json.dumps({"port": 3122, "url": "http://127.0.0.1:3122/"}), encoding="utf-8")
    runtime = {"port": port, "url": f"http://127.0.0.1:{port}/"}
    if pid is not None:
        runtime["pid"] = pid
    (root / "runtime.json").write_text(json.dumps(runtime), encoding="utf-8")
    return root


def test_pid_alive_checks_real_processes():
    assert dr._pid_alive(os.getpid()) is True
    assert dr._pid_alive(99999999) is False


def test_status_rejects_stale_runtime_with_dead_pid(tmp_path, monkeypatch):
    monkeypatch.setattr(dr, "DELIVERABLES_ROOT", tmp_path)
    monkeypatch.setattr(dr, "_port_open", lambda *args, **kwargs: True)
    _make_root(tmp_path, pid=99999999)

    state = dr.status("T1")

    assert state["running"] is False
    assert state["stale"] is True
    assert state["url"] is None
    assert state["preferred_port"] == 3122


def test_status_accepts_runtime_with_live_pid(tmp_path, monkeypatch):
    monkeypatch.setattr(dr, "DELIVERABLES_ROOT", tmp_path)
    monkeypatch.setattr(dr, "_port_open", lambda *args, **kwargs: True)
    monkeypatch.setattr(dr, "_pid_alive", lambda pid: True)
    _make_root(tmp_path, pid=4242, port=3124)

    state = dr.status("T1")

    assert state["running"] is True
    assert state["stale"] is False
    assert state["port"] == 3124
    assert state["url"] == "http://127.0.0.1:3124/"


def test_status_keeps_legacy_runtime_without_pid(tmp_path, monkeypatch):
    monkeypatch.setattr(dr, "DELIVERABLES_ROOT", tmp_path)
    monkeypatch.setattr(dr, "_port_open", lambda *args, **kwargs: True)
    _make_root(tmp_path, pid=None, port=3124)

    state = dr.status("T1")

    assert state["running"] is True
    assert state["stale"] is False
