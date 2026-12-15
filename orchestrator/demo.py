"""Runnable smoke flow for the P1 orchestration kernel + P4 sandbox executor.

P4 第一步改造说明（docs/skeleton.md 7.2 任务 C 的雏形）：
- 原来 demo 直接 finish_node 写死 result={"artifact": "simulated"}；
- 现在改为通过 P4 SandboxExecutor 驱动节点执行：真实走状态机迁移、
  按 agent-policy 判定重试/转人工、向异常记忆快照追加 AttemptRecord；
- LLMHandler 生成产物并按 代码/文档/测试 分类落盘到 artifacts/：
  未配置 LLM_API_KEY 时为确定性 mock 模式，配置后自动走真实模型
  （复用 P2 网关约定，见 orchestrator/sandbox/llm_handler.py）。
"""

from __future__ import annotations

from dataclasses import replace

from orchestrator.core.events import EventJournal
from orchestrator.core.orchestration_loop import LoopTerminal, run_task_graph
from orchestrator.core.run_records import RunOutcome, RunRecorder
from orchestrator.core.scheduler import schedule
from orchestrator.core.state_machine import TransitionEvent, transition_task
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus
from orchestrator.error_memory.error_memory import ExecutionSnapshot
from orchestrator.sandbox.executor import SandboxExecutor
from orchestrator.sandbox.llm_handler import LLMHandler
from orchestrator.report.flowchart import write_mermaid_flowchart
from orchestrator.report.run_report import ReportDataError, build_report, write_report


def run_smoke_flow(handler=None) -> dict[str, object]:
    task_graph = TaskGraph(
        graph_id="G-SMOKE",
        version="1.0",
        tasks=(
            TaskNode(
                task_id="T-01",
                title="Create API contract",
                role="architect",
                status=TaskStatus.PLANNED,
                priority=20,
            ),
            TaskNode(
                task_id="T-02",
                title="Implement API",
                role="backend",
                status=TaskStatus.PLANNED,
                dependencies=("T-01",),
                priority=10,
            ),
            TaskNode(
                task_id="T-03",
                title="Prepare UI mock",
                role="frontend",
                status=TaskStatus.PLANNED,
                priority=10,
            ),
        ),
    )
    schedule_result = schedule(task_graph)
    journal = EventJournal()
    recorder = RunRecorder(journal)
    recorder.start_run("R-SMOKE", task_graph.graph_id, task_graph.version)

    snapshot = ExecutionSnapshot(
        snapshot_id="snap-smoke-001",
        spec_raw="P4 冒烟演示：三任务执行",
        workflow_input=None,
    )
    executor = SandboxExecutor(
        recorder=recorder,
        handler=handler or LLMHandler(base_dir="artifacts", timeout_s=60),
        snapshot=snapshot,
    )
    generator_mode = executor.handler.generator_mode

    artifacts: dict[str, str] = {}
    escalated_tasks: list[str] = []

    def execute(task):
        outcome = executor.run_task("R-SMOKE", task)
        if outcome.result and "artifact" in outcome.result:
            artifacts[task.task_id] = str(outcome.result["artifact"])
        if outcome.escalated:
            escalated_tasks.append(task.task_id)
        return replace(task, status=TaskStatus(outcome.status))

    def demo_review(task):
        """Demo-only reviewer until P3 provides the real quality gate."""
        if task.status is TaskStatus.REVIEW:
            return transition_task(task, TransitionEvent.APPROVE)
        return task

    loop_result = run_task_graph(task_graph, execute, demo_review)

    run = recorder.finish_run(
        "R-SMOKE",
        (
            RunOutcome.COMPLETED
            if loop_result.terminal is LoopTerminal.COMPLETED
            else RunOutcome.FAILED
        ),
    )
    first_round = loop_result.rounds[0]

    flowchart_path = write_mermaid_flowchart(
        loop_result.graph,
        "artifacts/reports/flowchart.md",
    )

    try:
        report_markdown = build_report(
            run,
            journal.list_for_run("R-SMOKE"),
            task_graph,
        )
        report_path = str(write_report(report_markdown))
    except ReportDataError as exc:
        print(f"[P5-10] 运行报告生成跳过：{exc}")
        report_path = None

    return {
        "ordered_task_ids": schedule_result.ordered_task_ids,
        "runnable_task_ids": first_round.runnable_task_ids,
        "executed_task_ids": tuple(
            task_id
            for round_result in loop_result.rounds
            for task_id in round_result.executed_task_ids
        ),
        "terminal": loop_result.terminal.value,
        "rounds": len(loop_result.rounds),
        "run_status": run.status.value,
        "node_attempts": len(run.node_runs),
        "event_count": len(journal.list_for_run("R-SMOKE")),
        "artifacts": artifacts,
        "escalated_tasks": escalated_tasks,
        "attempt_records": len(snapshot.attempts),
        "generator_mode": generator_mode,
        "report_path": report_path,
        "flowchart": str(flowchart_path),
    }


if __name__ == "__main__":
    print(run_smoke_flow())
