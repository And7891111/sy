"""P4 按运行隔离的工作区与检查点。

作业3 要求（P4 第 3 条）：把代码和验证工具放在按运行隔离的工作区执行，
保存日志、退出结果和机器可读测试报告，提供检查点创建与恢复能力。

目录约定（相对仓库根）：::

    artifacts/runs/<run_id>/<task_id>/attempt-<n>/
        workspace/     # 本次尝试独占的代码工作区（验证命令的 cwd）
        inputs/        # 规格、设计、任务输入快照（输入引用）
        logs/          # 每条验证命令的完整输出
        reports/       # verification.json / verification.md / junit.xml
        checkpoints/   # 检查点归档（zip + manifest）

隔离规则：
- 每次尝试一个目录，重试不覆盖上一次的产物与日志（首次失败必须可回查）；
- 所有写入路径先归一化再校验是否越出工作区根目录，越界直接抛异常；
- 归档恢复只允许写回 workspace/，不允许写到任意系统路径。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from orchestrator.sandbox.exceptions import SandboxError

RUNS_ROOT = "artifacts/runs"

_SAFE_ID = re.compile(r"[^A-Za-z0-9._-]+")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class WorkspaceError(SandboxError):
    """工作区非法（路径越界、补丁不匹配、归档损坏），不可自动重试。"""

    code = "WORKSPACE_INVALID"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_id(value: str, field: str) -> str:
    cleaned = _SAFE_ID.sub("_", (value or "").strip())
    if not cleaned or cleaned in {".", ".."}:
        raise WorkspaceError(f"{field} 不能为空或包含非法字符", {field: value})
    return cleaned


@dataclass(frozen=True)
class CheckpointRecord:
    """一次检查点（可恢复到创建时的文件状态）。"""

    checkpoint_id: str
    run_id: str
    task_id: str
    attempt_no: int
    label: str
    created_at: str
    archive_ref: str
    file_count: int
    size_bytes: int
    digest: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "checkpoint_id": self.checkpoint_id,
            "run_id": self.run_id,
            "task_id": self.task_id,
            "attempt_no": self.attempt_no,
            "label": self.label,
            "created_at": self.created_at,
            "archive_ref": self.archive_ref,
            "file_count": self.file_count,
            "size_bytes": self.size_bytes,
            "digest": self.digest,
        }


@dataclass(frozen=True)
class SeedSource:
    """一个上游任务的已通过产物目录（作为本次尝试的依赖起点）。"""

    task_id: str
    attempt_no: int
    workspace_dir: Path
    verification_status: str = ""


@dataclass(frozen=True)
class FilePatch:
    """单文件补丁（unified diff）。"""

    old_path: str
    new_path: str
    # 每个 hunk：(old_start, ((前缀, 内容), ...))
    hunks: tuple[tuple[int, tuple[tuple[str, str], ...]], ...]
    is_new: bool = False


class RunWorkspace:
    """一次尝试独占的工作区。"""

    def __init__(
        self,
        run_id: str,
        task_id: str,
        attempt_no: int,
        root: str | Path = RUNS_ROOT,
    ) -> None:
        if attempt_no < 1:
            raise WorkspaceError("尝试编号必须从 1 开始", {"attempt_no": attempt_no})
        self.run_id = _safe_id(run_id, "run_id")
        self.task_id = _safe_id(task_id, "task_id")
        self.attempt_no = attempt_no
        self.base = Path(root).resolve() / self.run_id / self.task_id / f"attempt-{attempt_no}"
        self.workspace_dir = self.base / "workspace"
        self.inputs_dir = self.base / "inputs"
        self.logs_dir = self.base / "logs"
        self.reports_dir = self.base / "reports"
        self.checkpoints_dir = self.base / "checkpoints"

    # ---- 目录与引用 ----

    def ensure(self) -> "RunWorkspace":
        for path in (
            self.workspace_dir,
            self.inputs_dir,
            self.logs_dir,
            self.reports_dir,
            self.checkpoints_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
        return self

    def ref(self, path: str | Path) -> str:
        """把绝对路径转成仓库相对引用（供运行记录与前端打开）。"""
        resolved = Path(path).resolve()
        try:
            return resolved.relative_to(Path.cwd().resolve()).as_posix()
        except ValueError:
            return resolved.as_posix()

    def path_of(self, relative: str, *, base: str = "workspace") -> Path:
        """按工作区内的相对路径定位文件，越界一律拒绝。"""
        root = getattr(self, f"{base}_dir")
        candidate = (root / relative).resolve()
        if candidate != root and root not in candidate.parents:
            raise WorkspaceError(
                "路径越出工作区根目录，已拒绝写入",
                {"relative": relative, "base": base},
            )
        return candidate

    # ---- 读写 ----

    def write_text(self, relative: str, content: str, *, base: str = "workspace") -> Path:
        target = self.path_of(relative, base=base)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def write_json(self, relative: str, payload: Any, *, base: str = "workspace") -> Path:
        return self.write_text(
            relative,
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            base=base,
        )

    def read_text(self, relative: str, *, base: str = "workspace") -> str:
        return self.path_of(relative, base=base).read_text(encoding="utf-8")

    def exists(self, relative: str, *, base: str = "workspace") -> bool:
        return self.path_of(relative, base=base).is_file()

    def list_files(self, *, base: str = "workspace", suffixes: Iterable[str] = ()) -> tuple[str, ...]:
        root = getattr(self, f"{base}_dir")
        if not root.exists():
            return ()
        wanted = tuple(suffixes)
        items = [
            path.relative_to(root).as_posix()
            for path in sorted(root.rglob("*"))
            if path.is_file() and (not wanted or path.suffix in wanted)
        ]
        return tuple(items)

    def save_inputs(
        self,
        *,
        task: Mapping[str, Any],
        spec: Any = None,
        design: Any = None,
        extra: Mapping[str, Any] | None = None,
    ) -> str:
        """把本次尝试读到的规格/设计/任务写成输入快照，返回引用。"""
        payload = {
            "run_id": self.run_id,
            "task_id": self.task_id,
            "attempt_no": self.attempt_no,
            "captured_at": _now(),
            "task": dict(task),
            "spec": _jsonable(spec),
            "design": _jsonable(design),
            "extra": _jsonable(extra or {}),
        }
        path = self.write_json("input-snapshot.json", payload, base="inputs")
        return self.ref(path)

    # ---- 补丁 ----

    def apply_patch(self, patch_text: str, *, base: str = "workspace") -> tuple[str, ...]:
        """应用 unified diff，返回被修改的文件（相对工作区）。"""
        patches = parse_unified_diff(patch_text)
        if not patches:
            raise WorkspaceError("补丁为空或格式无法识别", {})
        touched: list[str] = []
        for item in patches:
            target_rel = item.new_path
            target = self.path_of(target_rel, base=base)
            original = (
                () if item.is_new or not target.exists()
                else tuple(target.read_text(encoding="utf-8").splitlines())
            )
            updated = _apply_hunks(original, item.hunks, target_rel)
            target.parent.mkdir(parents=True, exist_ok=True)
            newline = "\n" if updated else ""
            target.write_text("\n".join(updated) + newline, encoding="utf-8")
            touched.append(target_rel)
        return tuple(touched)

    # ---- 依赖产物注入 ----

    def seed_from(self, sources: Iterable[SeedSource]) -> dict[str, Any]:
        """把上游任务已验证的产物拷进本工作区，作为本次尝试的起点。

        三级隔离仍然保留（每个 attempt 独占目录），但被依赖的模块必须在场：
        例如 T-02 的实现 ``from app.t_01 import ...``，若工作区只有本任务文件，
        验证会在收集阶段直接 ImportError，看起来像"模型写错代码"，实际是
        工作区缺少依赖输入。拷贝清单写入 ``inputs/dependency-seed.json``，
        每个文件带 sha256，便于回溯"这次尝试到底看到了哪些上游版本"。

        已存在的文件不覆盖：本任务（或更早注入的同名文件）优先。
        """
        self.ensure()
        records: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        copied = 0
        for source in sources:
            root = Path(source.workspace_dir)
            record: dict[str, Any] = {
                "task_id": source.task_id,
                "attempt_no": source.attempt_no,
                "verification_status": source.verification_status,
                "workspace": self.ref(root),
                "files": [],
            }
            if not root.is_dir():
                record["missing"] = True
                records.append(record)
                continue
            for path in sorted(root.rglob("*")):
                if not path.is_file():
                    continue
                relative = path.relative_to(root).as_posix()
                if _is_noise(relative):
                    continue
                target = self.path_of(relative)
                payload = path.read_bytes()
                digest = "sha256:" + hashlib.sha256(payload).hexdigest()
                if target.exists():
                    skipped.append(
                        {
                            "path": relative,
                            "from": source.task_id,
                            "reason": "already_present",
                        }
                    )
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                copied += 1
                record["files"].append(
                    {"path": relative, "sha256": digest, "size_bytes": len(payload)}
                )
            records.append(record)
        manifest: dict[str, Any] = {
            "run_id": self.run_id,
            "task_id": self.task_id,
            "attempt_no": self.attempt_no,
            "seeded_at": _now(),
            "copied": copied,
            "sources": records,
            "skipped": skipped,
        }
        path = self.write_json("dependency-seed.json", manifest, base="inputs")
        manifest["manifest_ref"] = self.ref(path)
        return manifest

    # ---- 检查点 ----

    def create_checkpoint(self, label: str = "") -> CheckpointRecord:
        self.ensure()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        checkpoint_id = f"{self.task_id}-a{self.attempt_no}-{stamp}"
        archive = self.checkpoints_dir / f"{checkpoint_id}.zip"
        files = [
            path
            for path in sorted(self.workspace_dir.rglob("*"))
            if path.is_file()
        ]
        manifest = {
            "checkpoint_id": checkpoint_id,
            "run_id": self.run_id,
            "task_id": self.task_id,
            "attempt_no": self.attempt_no,
            "label": label,
            "created_at": _now(),
            "files": [path.relative_to(self.workspace_dir).as_posix() for path in files],
        }
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr("checkpoint.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for path in files:
                bundle.write(path, "workspace/" + path.relative_to(self.workspace_dir).as_posix())
        digest = "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()
        record = CheckpointRecord(
            checkpoint_id=checkpoint_id,
            run_id=self.run_id,
            task_id=self.task_id,
            attempt_no=self.attempt_no,
            label=label,
            created_at=manifest["created_at"],
            archive_ref=self.ref(archive),
            file_count=len(files),
            size_bytes=archive.stat().st_size,
            digest=digest,
        )
        self.write_json(f"{checkpoint_id}.json", record.as_dict(), base="checkpoints")
        return record

    def restore_checkpoint(self, checkpoint_id: str) -> CheckpointRecord:
        archive = self.checkpoints_dir / f"{checkpoint_id}.zip"
        if not archive.is_file():
            raise WorkspaceError(
                "找不到检查点归档", {"checkpoint_id": checkpoint_id}
            )
        with zipfile.ZipFile(archive) as bundle:
            names = bundle.namelist()
            payload = json.loads(bundle.read("checkpoint.json").decode("utf-8"))
            # 先清空再恢复：工作区是本尝试独占目录，不会影响其他运行
            if self.workspace_dir.exists():
                shutil.rmtree(self.workspace_dir)
            self.workspace_dir.mkdir(parents=True, exist_ok=True)
            for name in names:
                if not name.startswith("workspace/") or name.endswith("/"):
                    continue
                relative = name[len("workspace/"):]
                target = self.path_of(relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(bundle.read(name))
        return CheckpointRecord(
            checkpoint_id=checkpoint_id,
            run_id=self.run_id,
            task_id=self.task_id,
            attempt_no=self.attempt_no,
            label=str(payload.get("label") or ""),
            created_at=str(payload.get("created_at") or ""),
            archive_ref=self.ref(archive),
            file_count=len(payload.get("files") or []),
            size_bytes=archive.stat().st_size,
            digest="sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest(),
        )

    def list_checkpoints(self) -> tuple[CheckpointRecord, ...]:
        return tuple(
            CheckpointRecord(**json.loads(path.read_text(encoding="utf-8")))
            for path in sorted(self.checkpoints_dir.glob("*.json"))
        )


# ---- 补丁解析与套用（不依赖外部 git）----


def parse_unified_diff(patch_text: str) -> tuple[FilePatch, ...]:
    """解析 unified diff；忽略 index/diff --git 等头部信息。"""
    lines = patch_text.replace("\r\n", "\n").split("\n")
    if lines and not lines[-1]:
        lines.pop()  # 末尾换行不算 hunk 的空上下文行
    patches: list[FilePatch] = []
    current: dict[str, Any] | None = None
    hunks: list[tuple[int, list[tuple[str, str]]]] = []
    hunk: list[tuple[str, str]] | None = None
    hunk_start = 0

    def flush() -> None:
        nonlocal current, hunk
        if current is not None and hunks:
            patches.append(
                FilePatch(
                    old_path=current["old"],
                    new_path=current["new"],
                    hunks=tuple(
                        (start, tuple(items)) for start, items in hunks
                    ),
                    is_new=current["is_new"],
                )
            )
        current = None
        hunk = None
        hunks.clear()

    for line in lines:
        if line.startswith("--- "):
            if current is not None and hunks:
                flush()
            current = {
                "old": _strip_prefix(line[4:]),
                "new": "",
                "is_new": False,
            }
            continue
        if line.startswith("+++ ") and current is not None:
            current["new"] = _strip_prefix(line[4:])
            current["is_new"] = current["old"] == "/dev/null"
            continue
        if current is None:
            continue
        match = _HUNK.match(line)
        if match:
            if hunk is not None:
                hunks.append((hunk_start, hunk))
            hunk_start = int(match.group(1))
            hunk = []
            continue
        if hunk is None:
            continue
        if line.startswith("\\"):
            continue  # "\ No newline at end of file"
        if not line:
            # 补丁末尾空行可能是 hunk 的空上下文，也可能是文件分隔
            if hunk:
                hunk.append((" ", ""))
            continue
        prefix, body = line[0], line[1:]
        if prefix in {" ", "+", "-"}:
            hunk.append((prefix, body))
    if hunk is not None:
        hunks.append((hunk_start, hunk))
    flush()
    return tuple(item for item in patches if item.new_path and item.new_path != "/dev/null")


def _strip_prefix(value: str) -> str:
    path = value.split("\t")[0].strip()
    if path.startswith(("a/", "b/")):
        path = path[2:]
    return path


def _apply_hunks(
    original: tuple[str, ...],
    hunks: tuple[tuple[int, tuple[tuple[str, str], ...]], ...],
    relative: str,
) -> list[str]:
    result = list(original)
    offset = 0
    for old_start, items in hunks:
        old_lines = [body for prefix, body in items if prefix in {" ", "-"}]
        new_lines = [body for prefix, body in items if prefix in {" ", "+"}]
        # hunk 行号只作提示：优先在声明位置附近匹配，找不到再全文件搜索
        hint = old_start - 1 if old_lines else old_start
        anchor = _locate(result, old_lines, max(hint, offset))
        if anchor is None:
            raise WorkspaceError(
                "补丁上下文与目标文件不一致，无法应用",
                {"path": relative, "expected": old_lines[:3]},
            )
        result[anchor : anchor + len(old_lines)] = new_lines
        offset = anchor + len(new_lines)
    return result


def _locate(haystack: list[str], needle: list[str], hint: int) -> int | None:
    if not needle:
        return min(max(hint, 0), len(haystack))
    size = len(needle)
    limit = len(haystack) - size
    if limit < 0:
        return None
    preferred = min(max(hint, 0), limit)
    if haystack[preferred : preferred + size] == needle:
        return preferred
    for start in range(0, limit + 1):
        if haystack[start : start + size] == needle:
            return start
    return None


def _is_noise(relative: str) -> bool:
    """验证过程中产生的缓存与 Agent 说明不算依赖产物。"""
    parts = relative.split("/")
    if "__pycache__" in parts or relative.endswith((".pyc", ".pyo")):
        return True
    return relative == "dev-agent-notes.md"


def _jsonable(value: Any) -> Any:
    """把 dataclass / Mapping / tuple 转成可序列化结构（保持稳定顺序）。"""
    from dataclasses import asdict, is_dataclass

    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if is_dataclass(value) and not isinstance(value, type):
        return _jsonable(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return str(value)
