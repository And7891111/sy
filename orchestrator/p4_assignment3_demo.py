"""P4 作业3 全链路演示：共用 AI 调用 → 开发 Agent → 隔离工作区 → 验证 → 台账。

覆盖作业3 P4 的四条职责与验收方式：

1. 五个角色与 PM 节点共用同一个 ``AIClient``（统一参数/超时/错误/返回格式，
   密钥只来自后端环境变量）；
2. 开发 Agent 在需求讨论阶段评估实现难点与依赖，在执行阶段产出代码；
3. 产物落在 ``run → task → attempt`` 三级隔离工作区，验证执行器产出
   ``verification.json`` / junit.xml / 命令日志，并提供检查点恢复；
4. 每次调用与重试独立尝试编号，耗时、输入输出引用与错误都进台账，
   首次执行与重试分别可查。

默认无密钥跑 mock（确定性产物，CI 与本地都可跑）。配置 ``LLM_API_KEY``
后自动切真实模型，产物与验证报告仍是同一条链路、同一套字段。

运行::

    python -m orchestrator.p4_assignment3_demo
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping

from orchestrator.core.events import EventJournal
from orchestrator.core.orchestration_loop import LoopTerminal, run_task_graph
from orchestrator.core.run_records import RunOutcome, RunRecorder
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus
from orchestrator.error_memory.error_memory import ExecutionSnapshot
from orchestrator.quality.gate import PlannedTask
from orchestrator.quality.review import ArtifactEvidence, review_artifact
from orchestrator.sandbox.ai_client import (
    AIClient,
    AIConfig,
    SHARED_ROLES,
    role_profile,
)
from orchestrator.sandbox.attempts import AttemptLedger
from orchestrator.sandbox.dev_agent import DevAgent
from orchestrator.sandbox.dev_handler import DevAgentHandler, build_artifact_evidence
from orchestrator.sandbox.executor import SandboxExecutor
from orchestrator.sandbox.workspace import RunWorkspace

RUN_ID = "R-P4-A3"
RUNS_ROOT = "artifacts/runs"
REPORT_PATH = Path("artifacts/reports/p4-assignment3-summary.md")

SPEC_SUMMARY = {
    "spec_id": "SPEC-P4-A3",
    "title": "任务图校验与运行记录查询",
    "prd_id": "PRD-P4-A3",
    "requirements": "TASK-CHECK-01 校验任务图依赖与编号；RUN-LOG-01 按运行查询尝试记录",
}

DESIGN_SUMMARY = {
    "design_id": "DS-P4-A3",
    "version": "1.0",
    "modules": [
        "M-01 任务图校验（app/t_01.py，依赖无）",
        "M-02 运行记录查询（app/t_02.py，依赖 M-01）",
        "M-03 回归测试（tests/，依赖 M-01、M-02）",
    ],
}

TASKS: tuple[dict[str, Any], ...] = (
    {
        "task_id": "T-01",
        "title": "实现任务图校验接口",
        "role": "developer",
        "deliverable": "任务图校验接口与实现",
        "dependencies": (),
        "criteria": ("任务图校验接口与实现",),
        "test_ids": ("TEST-T-01",),
    },
    {
        "task_id": "T-02",
        "title": "实现运行记录查询接口",
        "role": "developer",
        "deliverable": "运行记录查询接口与实现",
        "dependencies": ("T-01",),
        "criteria": ("运行记录查询接口与实现",),
        "test_ids": ("TEST-T-02",),
    },
    {
        "task_id": "T-03",
        "title": "补两类接口的回归测试",
        "role": "tester",
        "deliverable": "回归测试用例",
        "dependencies": ("T-01", "T-02"),
        "criteria": ("回归测试用例",),
        "test_ids": ("TEST-T-03",),
    },
)


def build_task_graph() -> TaskGraph:
    return TaskGraph(
        graph_id="G-P4-A3",
        version="1.0",
        tasks=tuple(
            TaskNode(
                task_id=item["task_id"],
                title=item["title"],
                role=item["role"],
                status=TaskStatus.PLANNED,
                dependencies=item["dependencies"],
                priority=20 + index * 10,
                deliverable=item["deliverable"],
            )
            for index, item in enumerate(TASKS)
        ),
    )


def _discussion(client: AIClient, graph: TaskGraph) -> dict[str, Any]:
    """五个角色各提一次意见，再由 PM 节点汇总：证明共用同一调用入口。"""
    task_list = "；".join(
        f"{task.task_id} {task.title}（{task.role}）" for task in graph.tasks
    )
    opinions: list[dict[str, Any]] = []
    for role in SHARED_ROLES[:-1]:
        profile = role_profile(role)
        prompt = (
            f"规格：{SPEC_SUMMARY['title']}\n设计：{DESIGN_SUMMARY['modules']}\n"
            f"任务：{task_list}\n请以一个段落给出{profile.label}视角的意见与主要风险。"
        )
        response = client.call(role, prompt)
        opinions.append(
            {
                "role": role,
                "label": profile.label,
                "call_id": response.call_id,
                "mode": response.mode,
                "duration_ms": response.duration_ms,
                "excerpt": response.content.strip().splitlines()[0][:80],
            }
        )
    pm_prompt = (
        "以下是五角色意见摘要，请给出汇总结论与待澄清问题：\n"
        + "\n".join(f"- {item['label']}：{item['excerpt']}" for item in opinions)
    )
    pm_response = client.call("pm", pm_prompt)
    aggregation = {
        "role": "pm",
        "label": role_profile("pm").label,
        "call_id": pm_response.call_id,
        "mode": pm_response.mode,
        "duration_ms": pm_response.duration_ms,
        "excerpt": pm_response.content.strip().splitlines()[0][:120],
    }
    return {"opinions": opinions, "pm": aggregation}


def run_assignment3_demo(api_key: str | None = None) -> dict[str, Any]:
    client = AIClient(AIConfig(api_key=api_key) if api_key else AIConfig.from_env())
    graph = build_task_graph()
    journal = EventJournal()
    recorder = RunRecorder(journal)
    recorder.start_run(RUN_ID, graph.graph_id, graph.version)
    snapshot = ExecutionSnapshot(
        snapshot_id=f"snap-{RUN_ID}",
        spec_raw=json.dumps(SPEC_SUMMARY, ensure_ascii=False),
        workflow_input=None,
    )

    discussion = _discussion(client, graph)

    # 开发 Agent：讨论阶段逐个任务评估实现难点与依赖
    dev_agent = DevAgent(
        client,
        # 仅演示用失败注入：T-01 第 1 次尝试故意留语法错误，触发"首次失败 → 重试"
        mock_defects={("T-01", 1): "syntax"},
    )
    assessments = {
        item["task_id"]: dev_agent.assess(
            next(task for task in graph.tasks if task.task_id == item["task_id"]),
            spec_summary=json.dumps(SPEC_SUMMARY, ensure_ascii=False),
            design_summary=json.dumps(DESIGN_SUMMARY, ensure_ascii=False),
            peers=[entry["label"] for entry in discussion["opinions"]],
        ).as_dict()
        for item in TASKS
    }

    ledger = AttemptLedger(RUN_ID, RUNS_ROOT)
    handler = DevAgentHandler(
        run_id=RUN_ID,
        client=client,
        dev_agent=dev_agent,
        ledger=ledger,
        workspace_root=RUNS_ROOT,
        spec=SPEC_SUMMARY,
        design=DESIGN_SUMMARY,
        criteria_by_task={item["task_id"]: item["criteria"] for item in TASKS},
        tests_by_task={item["task_id"]: item["test_ids"] for item in TASKS},
    )
    executor = SandboxExecutor(
        recorder=recorder,
        handler=handler,
        snapshot=snapshot,
        retry_backoff_s=0,
    )

    execution_results: dict[str, dict[str, Any]] = {}
    gate_decisions: list[dict[str, Any]] = []
    returns: dict[str, int] = {}

    def execute(task: TaskNode) -> TaskNode:
        outcome = executor.run_task(RUN_ID, task)
        if outcome.result:
            execution_results[task.task_id] = outcome.result
        return replace(task, status=TaskStatus(outcome.status))

    def review(task: TaskNode) -> TaskNode:
        item = next(entry for entry in TASKS if entry["task_id"] == task.task_id)
        planned = PlannedTask(
            criteria=item["criteria"],
            requirement_ids=("REQ-TASK-CHECK-01", "REQ-RUN-LOG-01"),
            test_ids=item["test_ids"],
        )
        evidence = ArtifactEvidence(
            **build_artifact_evidence(execution_results.get(task.task_id, {}))
        )
        result = review_artifact(
            task,
            planned,
            evidence,
            previous_returns=returns.get(task.task_id, 0),
        )
        gate_decisions.append(
            {
                "task_id": task.task_id,
                "attempt_no": execution_results.get(task.task_id, {}).get("attempt_no"),
                "decision": result.assessment.decision,
                "score": result.assessment.score,
                "issues": [issue.code for issue in result.assessment.issues],
            }
        )
        if result.assessment.decision == "RETURN_TO_P4":
            returns[task.task_id] = returns.get(task.task_id, 0) + 1
        return result.task

    loop_result = run_task_graph(graph, execute, review)
    terminal = loop_result.terminal
    run = recorder.finish_run(
        RUN_ID,
        RunOutcome.COMPLETED if terminal is LoopTerminal.COMPLETED else RunOutcome.FAILED,
    )

    ledger.persist()
    attempts = {
        task_id: {
            "first": _attempt_view(ledger.first(task_id)),
            "retries": [_attempt_view(item) for item in ledger.retries(task_id)],
            "count": len(ledger.list_for_task(task_id)),
        }
        for task_id in (item["task_id"] for item in TASKS)
    }

    # 检查点恢复：回到 T-01 第 1 次尝试"刚生成、未验证"的状态
    checkpoint = None
    workspace = RunWorkspace(RUN_ID, "T-01", 1, RUNS_ROOT)
    if workspace.list_checkpoints():
        record = workspace.list_checkpoints()[-1]
        # 只比对源代码文件：验证过程产生的 __pycache__ 不属于检查点内容
        sources = lambda items: tuple(
            item
            for item in items
            if "__pycache__" not in item and not item.endswith((".pyc", ".pyo"))
        )
        before = sources(workspace.list_files())
        restored = workspace.restore_checkpoint(record.checkpoint_id)
        after = sources(workspace.list_files())
        checkpoint = {
            "checkpoint_id": record.checkpoint_id,
            "archive": record.archive_ref,
            "file_count": record.file_count,
            "restored_digest": restored.digest,
            "files_match": before == after,
            "restored_files": list(after),
        }

    summary: dict[str, Any] = {
        "run_id": RUN_ID,
        "generator_mode": client.mode,
        "client": client.describe(),
        "discussion": discussion,
        "implementation_assessments": assessments,
        "terminal": terminal.value,
        "run_status": run.status.value,
        "node_attempts": len(run.node_runs),
        "attempt_ledger": ledger.summary(),
        "attempts": attempts,
        "gate_decisions": gate_decisions,
        "checkpoint": checkpoint,
        "verification_reports": {
            task_id: execution_results.get(task_id, {}).get("verification", {}).get("report")
            for task_id in (item["task_id"] for item in TASKS)
        },
        "acceptance": {
            "shared_client_covers_five_roles_and_pm": [item["role"] for item in discussion["opinions"]]
            + ["pm"],
            "artifact_and_verification_report_openable": all(
                item.get("verification", {}).get("report") for item in execution_results.values()
            ),
            "first_attempt_queryable": all(
                value["first"] is not None for value in attempts.values()
            ),
            "retry_queryable": bool(attempts["T-01"]["retries"]),
            "checkpoint_restorable": bool(checkpoint and checkpoint["files_match"]),
        },
    }

    report_path = _write_report(summary, execution_results, snapshot)
    summary["summary_report"] = str(report_path)
    return summary


def _attempt_view(attempt) -> dict[str, Any] | None:
    if attempt is None:
        return None
    return {
        "attempt_no": attempt.attempt_no,
        "status": attempt.status,
        "verification_status": attempt.verification_status,
        "duration_ms": attempt.duration_ms,
        "report_ref": attempt.report_ref,
        "artifact_refs": list(attempt.output_refs),
        "ai_calls": [call["call_id"] for call in attempt.ai_calls],
        "error": attempt.error,
        "retry_of": attempt.retry_of,
    }


def _write_report(
    summary: Mapping[str, Any],
    execution_results: Mapping[str, Mapping[str, Any]],
    snapshot: ExecutionSnapshot,
) -> Path:
    lines = [
        "# P4 作业3 验收证据：模型接入与执行工具",
        "",
        f"- 运行编号：`{summary['run_id']}`",
        f"- 生成模式：`{summary['generator_mode']}`（设置 `LLM_API_KEY` 后为 real）",
        f"- 编排终态：`{summary['terminal']}` · P1 运行记录：{summary['node_attempts']} 条节点尝试",
        f"- 异常记忆快照追加：{len(snapshot.attempts)} 条",
        "",
        "## 1. 五个角色与 PM 共用调用入口",
        "",
        "| 角色 | 调用编号 | 模式 | 耗时(ms) |",
        "| --- | --- | --- | --- |",
    ]
    for item in [*summary["discussion"]["opinions"], summary["discussion"]["pm"]]:
        lines.append(
            f"| {item['label']} | `{item['call_id']}` | {item['mode']} | {item['duration_ms']} |"
        )
    lines += [
        "",
        "## 2. 开发 Agent 讨论阶段评估",
        "",
        "| 任务 | 难度 | 工作量(h) | 风险 | 依赖 | 预计文件 | 待澄清问题 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for task_id, item in summary["implementation_assessments"].items():
        lines.append(
            f"| {task_id} | {item['difficulty']} | {item['effort_hours']} | {item['risk_level']} "
            f"| {', '.join(item['dependencies']) or '—'} | {', '.join(item['expected_files'])} "
            f"| {'；'.join(item['open_questions']) or '—'} |"
        )
    lines += [
        "",
        "## 3. 尝试台账：首次执行与重试分别可查",
        "",
        "| 任务 | 尝试 | 执行状态 | 验证结论 | 耗时(ms) | 模型调用 | 验证报告 |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for task_id, value in summary["attempts"].items():
        for attempt in [value["first"], *value["retries"]]:
            if attempt is None:
                continue
            lines.append(
                f"| {task_id} | #{attempt['attempt_no']} | {attempt['status']} "
                f"| {attempt['verification_status']} | {attempt['duration_ms']} "
                f"| {', '.join(attempt['ai_calls']) or '—'} | `{attempt['report_ref']}` |"
            )
    lines += [
        "",
        "## 4. 产物与验证证据",
        "",
        "| 任务 | 工作区 | 产物 | 验证结论 | 用例（通过/失败/跳过） | 检查点 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for task_id, result in execution_results.items():
        tests = result.get("verification", {}).get("tests", {})
        lines.append(
            f"| {task_id} | `{result.get('workspace')}` | {len(result.get('artifacts') or [])} 个 "
            f"| {result.get('verification', {}).get('status')} "
            f"| {tests.get('passed', 0)}/{tests.get('failed', 0)}/{tests.get('skipped', 0)} "
            f"| `{(result.get('checkpoint') or {}).get('checkpoint_id', '—')}` |"
        )
    if summary["checkpoint"]:
        checkpoint = summary["checkpoint"]
        lines += [
            "",
            "### 检查点恢复",
            "",
            f"- 归档：`{checkpoint['archive']}`（{checkpoint['file_count']} 个文件）",
            f"- 恢复后文件与创建时一致：**{'是' if checkpoint['files_match'] else '否'}**",
            f"- 恢复内容：{', '.join(checkpoint['restored_files']) or '（空）'}",
        ]
    lines += [
        "",
        "## 5. 质量门禁判定（P3 消费 P4 证据）",
        "",
        "| 任务 | 尝试 | 结论 | 分数 | 问题 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in summary["gate_decisions"]:
        lines.append(
            f"| {item['task_id']} | #{item['attempt_no']} | {item['decision']} "
            f"| {item['score']} | {', '.join(item['issues']) or '—'} |"
        )
    lines += [
        "",
        "## 6. 验收自查",
        "",
        f"- 共用调用覆盖的五角色与 PM：{', '.join(summary['acceptance']['shared_client_covers_five_roles_and_pm'])}",
        f"- 可打开产物与对应验证报告：{summary['acceptance']['artifact_and_verification_report_openable']}",
        f"- 首次执行记录可查：{summary['acceptance']['first_attempt_queryable']}",
        f"- 重试记录可查（T-01）：{summary['acceptance']['retry_queryable']}",
        f"- 检查点可恢复：{summary['acceptance']['checkpoint_restorable']}",
        "",
        "## 7. 原始摘要",
        "",
        "```json",
        json.dumps(summary, ensure_ascii=False, indent=2, default=str),
        "```",
        "",
    ]
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines), encoding="utf-8")
    return REPORT_PATH


def main() -> None:
    summary = run_assignment3_demo()
    print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
