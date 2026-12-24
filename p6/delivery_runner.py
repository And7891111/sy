"""Run the generated deliverable apps on the local machine.

The generated apps pick a free port automatically, so the runner only has to
start them and report the address they actually listen on.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .delivery_builder import DELIVERABLES_ROOT

RUNTIME_FILE = "runtime.json"
LOG_FILE = "server.log"
HOST = "127.0.0.1"


def _root(trial_id: str) -> Path:
    root = (DELIVERABLES_ROOT / trial_id).resolve()
    if not (root / "app.py").is_file():
        raise ValueError("该试运行还没有生成可运行的交付物")
    return root


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _port_open(port: int, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((HOST, port), timeout=timeout):
            return True
    except OSError:
        return False


def _pid_alive(pid: int) -> bool:
    """判断 runtime.json 记录的进程是否仍存在。"""
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _manifest(root: Path) -> dict[str, Any]:
    return _read_json(root / "manifest.json")


def status(trial_id: str) -> dict[str, Any]:
    """报告生成应用当前是否在运行，以及实际访问地址。"""
    root = _root(trial_id)
    runtime = _read_json(root / RUNTIME_FILE)
    port = runtime.get("port")
    pid = runtime.get("pid")
    has_pid = isinstance(pid, int) and pid > 0
    port_open = isinstance(port, int) and _port_open(port)
    stale = has_pid and port_open and not _pid_alive(pid)
    running = port_open and (not has_pid or _pid_alive(pid))
    manifest = _manifest(root)
    return {
        "ok": True,
        "trial_id": trial_id,
        "running": running,
        "stale": stale,
        "pid": pid if running else None,
        "port": port if running else None,
        "url": runtime.get("url") if running else None,
        "preferred_port": manifest.get("port"),
        "preferred_url": manifest.get("url"),
    }


def start(trial_id: str) -> dict[str, Any]:
    """启动生成的应用；已在运行时直接返回当前地址。"""
    root = _root(trial_id)
    current = status(trial_id)
    if current["running"]:
        return current

    manifest = _manifest(root)
    port = manifest.get("port")
    if not isinstance(port, int):
        port = 3100
    runtime_path = root / RUNTIME_FILE
    if runtime_path.is_file():
        runtime_path.unlink()

    log_path = root / LOG_FILE
    log_file = open(log_path, "a", encoding="utf-8")
    options: dict[str, Any] = {
        "cwd": str(root),
        "stdout": log_file,
        "stderr": subprocess.STDOUT,
        "stdin": subprocess.DEVNULL,
    }
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        options["start_new_session"] = True
    try:
        process = subprocess.Popen(
            [sys.executable, "app.py", "--port", str(port)], **options)
    finally:
        log_file.close()

    deadline = time.time() + 15
    while time.time() < deadline:
        runtime = _read_json(runtime_path)
        candidate = runtime.get("port")
        if isinstance(candidate, int) and _port_open(candidate):
            return {
                "ok": True,
                "trial_id": trial_id,
                "running": True,
                "pid": process.pid,
                "port": candidate,
                "url": runtime.get("url") or f"http://{HOST}:{candidate}/",
                "preferred_port": manifest.get("port"),
            }
        if process.poll() is not None:
            break
        time.sleep(0.2)
    tail = ""
    if log_path.is_file():
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-400:]
    return {
        "ok": False,
        "trial_id": trial_id,
        "running": False,
        "error": "应用启动失败，请查看 server.log",
        "log": tail,
    }


def stop(trial_id: str) -> dict[str, Any]:
    """停止正在运行的生成应用。"""
    root = _root(trial_id)
    runtime = _read_json(root / RUNTIME_FILE)
    pid = runtime.get("pid")
    stopped = False
    if isinstance(pid, int) and pid > 0:
        try:
            os.kill(pid, signal.SIGTERM)
            stopped = True
        except OSError:
            stopped = False
    deadline = time.time() + 5
    port = runtime.get("port")
    while isinstance(port, int) and time.time() < deadline:
        if not _port_open(port):
            break
        time.sleep(0.2)
    if runtime_path_exists(root):
        try:
            (root / RUNTIME_FILE).unlink()
        except OSError:
            pass
    still_running = isinstance(port, int) and _port_open(port)
    return {"ok": True, "trial_id": trial_id, "running": still_running,
            "stopped": not still_running, "killed": stopped}


def runtime_path_exists(root: Path) -> bool:
    return (root / RUNTIME_FILE).is_file()
