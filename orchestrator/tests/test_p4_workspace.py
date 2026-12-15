"""P4 隔离工作区与检查点测试：越界防护、补丁应用、检查点恢复。"""

from __future__ import annotations

import pytest

from orchestrator.sandbox.workspace import (
    RunWorkspace,
    SeedSource,
    WorkspaceError,
    parse_unified_diff,
)


def _workspace(tmp_path, attempt_no: int = 1) -> RunWorkspace:
    return RunWorkspace("R-T", "T-01", attempt_no, tmp_path).ensure()


def test_attempts_are_isolated_directories(tmp_path):
    first = _workspace(tmp_path, 1)
    second = _workspace(tmp_path, 2)

    first.write_text("app/x.py", "VALUE = 1\n")
    second.write_text("app/x.py", "VALUE = 2\n")

    assert first.read_text("app/x.py") == "VALUE = 1\n"
    assert second.read_text("app/x.py") == "VALUE = 2\n"
    assert first.workspace_dir != second.workspace_dir


@pytest.mark.parametrize("relative", ["../escape.py", "app/../../escape.py", "/abs/escape.py"])
def test_path_traversal_is_rejected(tmp_path, relative):
    workspace = _workspace(tmp_path)

    with pytest.raises(WorkspaceError):
        workspace.write_text(relative, "bad")


def test_apply_patch_updates_existing_file(tmp_path):
    workspace = _workspace(tmp_path)
    workspace.write_text("app/x.py", "def run():\n    return 1\n")
    patch = (
        "--- a/app/x.py\n"
        "+++ b/app/x.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def run():\n"
        "-    return 1\n"
        "+    return 2\n"
    )

    touched = workspace.apply_patch(patch)

    assert touched == ("app/x.py",)
    assert "return 2" in workspace.read_text("app/x.py")


def test_apply_patch_creates_new_file(tmp_path):
    workspace = _workspace(tmp_path)
    patch = (
        "--- /dev/null\n"
        "+++ b/app/new.py\n"
        "@@ -0,0 +1,2 @@\n"
        "+VALUE = 1\n"
        "+NAME = 'new'\n"
    )

    workspace.apply_patch(patch)

    assert workspace.read_text("app/new.py") == "VALUE = 1\nNAME = 'new'\n"


def test_patch_context_mismatch_is_reported(tmp_path):
    workspace = _workspace(tmp_path)
    workspace.write_text("app/x.py", "def run():\n    return 1\n")
    patch = (
        "--- a/app/x.py\n"
        "+++ b/app/x.py\n"
        "@@ -1,2 +1,2 @@\n"
        "-def other():\n"
        "+def other2():\n"
        "     return 1\n"
    )

    with pytest.raises(WorkspaceError) as excinfo:
        workspace.apply_patch(patch)

    assert "补丁" in excinfo.value.message


def test_parse_unified_diff_reads_hunk_headers():
    patches = parse_unified_diff(
        "diff --git a/a.py b/a.py\n"
        "--- a/a.py\n"
        "+++ b/a.py\n"
        "@@ -3,2 +3,3 @@\n"
        " keep\n"
        "+added\n"
        " tail\n"
    )

    assert len(patches) == 1
    assert patches[0].new_path == "a.py"
    assert patches[0].hunks[0][0] == 3


def test_checkpoint_restore_returns_to_created_state(tmp_path):
    workspace = _workspace(tmp_path)
    workspace.write_text("app/x.py", "VALUE = 1\n")
    checkpoint = workspace.create_checkpoint(label="生成完成")

    workspace.write_text("app/x.py", "VALUE = 2\n")
    workspace.write_text("app/extra.py", "EXTRA = True\n")
    restored = workspace.restore_checkpoint(checkpoint.checkpoint_id)

    assert restored.checkpoint_id == checkpoint.checkpoint_id
    assert workspace.read_text("app/x.py") == "VALUE = 1\n"
    assert not workspace.exists("app/extra.py")
    assert len(workspace.list_checkpoints()) == 1
    assert checkpoint.digest.startswith("sha256:")


def test_input_snapshot_records_task_spec_and_design(tmp_path):
    workspace = _workspace(tmp_path)

    ref = workspace.save_inputs(
        task={"task_id": "T-01", "title": "实现"},
        spec={"spec_id": "SPEC-1"},
        design={"design_id": "DS-1"},
        extra={"feedback": "上次测试失败"},
    )

    snapshot = workspace.read_text("input-snapshot.json", base="inputs")
    assert "SPEC-1" in snapshot and "DS-1" in snapshot and "上次测试失败" in snapshot
    assert ref.endswith("inputs/input-snapshot.json")


def test_seed_from_copies_upstream_sources_and_records_digest(tmp_path):
    upstream = RunWorkspace("R-T", "T-00", 1, tmp_path).ensure()
    upstream.write_text("app/base.py", "VALUE = 1\n")
    upstream.write_text("tests/test_base.py", "TEST_IDS = ['TEST-T-00']\n")
    upstream.write_text("dev-agent-notes.md", "上游说明")
    cache = upstream.workspace_dir / "app" / "__pycache__"
    cache.mkdir(parents=True)
    (cache / "base.cpython-313.pyc").write_bytes(b"cache")

    downstream = _workspace(tmp_path)
    manifest = downstream.seed_from(
        [SeedSource("T-00", 1, upstream.workspace_dir, "VERIFIED")]
    )

    assert downstream.read_text("app/base.py") == "VALUE = 1\n"
    assert downstream.exists("tests/test_base.py")
    # 缓存与上游说明不属于依赖产物
    assert not downstream.exists("app/__pycache__/base.cpython-313.pyc")
    assert not downstream.exists("dev-agent-notes.md")
    assert manifest["copied"] == 2
    source = manifest["sources"][0]
    assert source["task_id"] == "T-00"
    assert source["verification_status"] == "VERIFIED"
    assert all(item["sha256"].startswith("sha256:") for item in source["files"])
    assert downstream.exists("dependency-seed.json", base="inputs")


def test_seed_from_does_not_overwrite_attempt_own_files(tmp_path):
    upstream = RunWorkspace("R-T", "T-00", 1, tmp_path).ensure()
    upstream.write_text("app/base.py", "FROM_UPSTREAM = True\n")

    downstream = _workspace(tmp_path)
    downstream.write_text("app/base.py", "LOCAL = True\n")

    manifest = downstream.seed_from([SeedSource("T-00", 1, upstream.workspace_dir)])

    assert downstream.read_text("app/base.py") == "LOCAL = True\n"
    assert manifest["copied"] == 0
    assert manifest["skipped"][0]["reason"] == "already_present"


def test_seed_from_reports_missing_source_without_raising(tmp_path):
    manifest = _workspace(tmp_path).seed_from(
        [SeedSource("T-99", 1, tmp_path / "not-exists")]
    )

    assert manifest["copied"] == 0
    assert manifest["sources"][0]["missing"] is True
