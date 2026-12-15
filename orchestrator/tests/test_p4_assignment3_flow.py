"""P4 作业3 集成测试：开发 Agent、执行处理器、尝试台账与 P3 证据衔接。"""

from __future__ import annotations

import json
from dataclasses import replace

from orchestrator.core.events import EventJournal
from orchestrator.core.orchestration_loop import LoopTerminal, run_task_graph
from orchestrator.core.run_records import RunRecorder
from orchestrator.core.task_graph import TaskGraph, TaskNode, TaskStatus
from orchestrator.quality.gate import PlannedTask
from orchestrator.quality.review import ArtifactEvidence, review_artifact
from orchestrator.sandbox.ai_client import AIClient, AIConfig
from orchestrator.sandbox.attempts import (
    FAILED,
    VERIFICATION_FAILED,
    VERIFIED,
    AttemptLedger,
)
from orchestrator.sandbox.dev_agent import DevAgent
from orchestrator.sandbox.dev_handler import DevAgentHandler, build_artifact_evidence
from orchestrator.sandbox.executor import SandboxExecutor
from orchestrator.sandbox.workspace import RunWorkspace

TASK = TaskNode(
    task_id="T-01",
    title="实现任务图校验接口",
    role="developer",
    status=TaskStatus.READY,
    deliverable="任务图校验接口与实现",
)
CRITERIA = ("任务图校验接口与实现",)
TEST_IDS = ("TEST-T-01",)


def _client() -> AIClient:
    return AIClient(AIConfig(api_key=None), env={})


def _handler(tmp_path, defects=None) -> DevAgentHandler:
    client = _client()
    return DevAgentHandler(
        run_id="R-FLOW",
        client=client,
        dev_agent=DevAgent(client, mock_defects=defects or {}),
        ledger=AttemptLedger("R-FLOW", tmp_path),
        workspace_root=str(tmp_path),
        spec={"spec_id": "SPEC-FLOW", "title": "任务图校验"},
        design={"design_id": "DS-FLOW", "version": "1.0"},
        criteria_by_task={"T-01": CRITERIA},
        tests_by_task={"T-01": TEST_IDS},
    )


def test_dev_agent_assessment_reports_difficulty_and_dependencies():
    agent = DevAgent(_client())

    assessment = agent.assess(
        replace(TASK, dependencies=("T-00",), deliverable="安全鉴权接口实现")
    )

    assert assessment.difficulty == "high"
    assert assessment.risk_level == "high"
    assert assessment.dependencies == ("T-00",)
    assert assessment.expected_files
    assert any("鉴权" in risk or "安全" in risk for risk in assessment.risks)


def test_dev_agent_executes_into_isolated_workspace(tmp_path):
    agent = DevAgent(_client())
    workspace = RunWorkspace("R-FLOW", "T-01", 1, tmp_path).ensure()

    implementation = agent.implement(TASK, workspace, attempt_no=1, test_ids=TEST_IDS)

    assert implementation.mode == "mock"
    assert "app/t_01.py" in implementation.paths
    assert "TEST-T-01" in workspace.read_text("tests/test_t_01.py")
    assert workspace.read_text("dev-agent-notes.md")


def test_execution_result_feeds_p3_gate_without_missing_criteria(tmp_path):
    handler = _handler(tmp_path)

    result = handler.execute(TASK, 1)

    evidence = ArtifactEvidence(**build_artifact_evidence(result))
    review = review_artifact(
        replace(TASK, status=TaskStatus.REVIEW),
        PlannedTask(criteria=CRITERIA, requirement_ids=("REQ-1",), test_ids=TEST_IDS),
        evidence,
    )

    assert result["status"] == "SUCCEEDED"
    assert result["verification"]["status"] == "PASSED"
    assert result["criterion_results"] == {CRITERIA[0]: True}
    assert result["test_results"] == {TEST_IDS[0]: True}
    assert review.assessment.decision == "PASS"
    assert review.assessment.score == 100


def test_execution_result_carries_attempt_and_evidence_refs(tmp_path):
    handler = _handler(tmp_path, defects={("T-01", 1): "syntax"})

    result = handler.execute(TASK, 1)

    attempt = handler.ledger.first("T-01")
    assert attempt is not None
    assert attempt.attempt_no == 1
    assert attempt.status == FAILED
    assert attempt.verification_status == VERIFICATION_FAILED
    assert attempt.input_refs and attempt.output_refs
    assert attempt.report_ref == result["verification"]["report"]
    assert attempt.ai_calls and attempt.ai_calls[0]["call_id"].startswith("AI-developer-")
    assert attempt.duration_ms >= 0
    assert attempt.error["code"] == "VERIFICATION_FAILED"
    assert result["checkpoint"]["checkpoint_id"].startswith("T-01-a1-")


def test_first_attempt_and_retry_are_separately_queryable_and_persisted(tmp_path):
    handler = _handler(tmp_path, defects={("T-01", 1): "syntax"})

    first = handler.execute(TASK, 1)
    retry = handler.execute(TASK, 2)

    assert first["status"] == "FAILED"
    assert retry["status"] == "SUCCEEDED"

    ledger = handler.ledger
    assert ledger.first("T-01").attempt_no == 1
    assert ledger.first("T-01").verification_status == VERIFICATION_FAILED
    retries = ledger.retries("T-01")
    assert len(retries) == 1
    assert retries[0].attempt_no == 2
    assert retries[0].verification_status == VERIFIED
    assert retries[0].retry_of == 1

    summary = ledger.summary()["tasks"]["T-01"]
    assert summary == {
        "attempts": 2,
        "first_status": VERIFICATION_FAILED,
        "final_status": VERIFIED,
        "retried": True,
    }

    # 落盘后可读回：进程重启仍能分别查到首次执行与重试
    reloaded = AttemptLedger.load("R-FLOW", tmp_path)
    assert reloaded.first("T-01").verification_status == VERIFICATION_FAILED
    assert [item.attempt_no for item in reloaded.retries("T-01")] == [2]
    payload = json.loads((tmp_path / "R-FLOW" / "attempts.json").read_text(encoding="utf-8"))
    assert payload["schema"] == "p4.attempts/1.0"
    assert len(payload["attempts"]) == 2


def test_attempt_numbers_must_increase_monotonically(tmp_path):
    handler = _handler(tmp_path)
    handler.execute(TASK, 1)

    # P1 若给出重复编号，台账必须拒绝，避免覆盖首次记录
    import pytest

    from orchestrator.sandbox.attempts import AttemptLedgerError

    with pytest.raises(AttemptLedgerError):
        handler.execute(TASK, 1)


class _JsonTransport:
    """真实模式的传输替身：按顺序返回预设的 OpenAI 兼容响应。"""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    def post(self, url, headers, payload, timeout_s):
        self.calls.append({"url": url, "headers": dict(headers), "payload": payload})
        return {"choices": [{"message": {"content": self.payloads.pop(0)}}]}


def test_real_mode_dev_agent_writes_model_produced_files(tmp_path):
    """有密钥时走真实网关分支：解析模型 JSON 并落盘（用传输替身，不联网）。"""
    assessment_json = json.dumps(
        {
            "difficulty": "medium",
            "effort_hours": 2.5,
            "risk_level": "medium",
            "risks": ["依赖接口变更"],
            "dependencies": [],
            "expected_files": ["app/t_01.py"],
            "open_questions": [],
            "approach": "先实现再补测试",
        }
    )
    implementation_json = json.dumps(
        {
            "files": [
                {"path": "app/t_01.py", "content": "def run():\n    return 'ok'\n"}
            ],
            "notes": "模型生成的实现",
        }
    )
    transport = _JsonTransport([assessment_json, implementation_json])
    client = AIClient(AIConfig(api_key="sk-test", model="fake-model"), transport=transport, env={})
    agent = DevAgent(client)
    workspace = RunWorkspace("R-FLOW", "T-01", 1, tmp_path).ensure()

    assessment = agent.assess(TASK, spec_summary="规格", design_summary="设计")
    implementation = agent.implement(TASK, workspace, attempt_no=1, test_ids=TEST_IDS)

    assert assessment.mode == "real"
    assert assessment.effort_hours == 2.5
    assert implementation.mode == "real"
    assert workspace.read_text("app/t_01.py") == "def run():\n    return 'ok'\n"
    assert transport.calls[0]["url"].endswith("/chat/completions")
    assert transport.calls[0]["headers"]["Authorization"] == "Bearer sk-test"
    assert client.calls[-1].mode == "real"
    assert client.calls[-1].status == "SUCCEEDED"


def test_orchestration_retries_after_gate_return_and_keeps_evidence(tmp_path):
    graph = TaskGraph(
        graph_id="G-FLOW",
        version="1.0",
        tasks=(
            TASK,
            TaskNode(
                task_id="T-02",
                title="补回归测试",
                role="tester",
                dependencies=("T-01",),
                deliverable="回归测试用例",
            ),
        ),
    )
    journal = EventJournal()
    recorder = RunRecorder(journal)
    recorder.start_run("R-FLOW", graph.graph_id, graph.version)

    criteria = {item.task_id: (item.deliverable,) for item in graph.tasks}
    tests = {item.task_id: (f"TEST-{item.task_id}",) for item in graph.tasks}
    client = _client()
    handler = DevAgentHandler(
        run_id="R-FLOW",
        client=client,
        dev_agent=DevAgent(client, mock_defects={("T-01", 1): "syntax"}),
        ledger=AttemptLedger("R-FLOW", tmp_path),
        workspace_root=str(tmp_path),
        criteria_by_task=criteria,
        tests_by_task=tests,
    )
    executor = SandboxExecutor(recorder=recorder, handler=handler, retry_backoff_s=0)

    results: dict[str, dict] = {}
    decisions: list[str] = []
    returns: dict[str, int] = {}

    def execute(task):
        outcome = executor.run_task("R-FLOW", task)
        if outcome.result:
            results[task.task_id] = outcome.result
        return replace(task, status=TaskStatus(outcome.status))

    def review(task):
        planned = PlannedTask(
            criteria=criteria[task.task_id],
            requirement_ids=("REQ-1",),
            test_ids=tests[task.task_id],
        )
        evidence = ArtifactEvidence(
            **build_artifact_evidence(results.get(task.task_id, {}))
        )
        reviewed = review_artifact(
            task, planned, evidence, previous_returns=returns.get(task.task_id, 0)
        )
        decisions.append(f"{task.task_id}:{reviewed.assessment.decision}")
        if reviewed.assessment.decision == "RETURN_TO_P4":
            returns[task.task_id] = returns.get(task.task_id, 0) + 1
        return reviewed.task

    loop = run_task_graph(graph, execute, review)

    assert loop.terminal is LoopTerminal.COMPLETED
    assert decisions == ["T-01:RETURN_TO_P4", "T-01:PASS", "T-02:PASS"]
    assert [item.attempt_no for item in handler.ledger.list_for_task("T-01")] == [1, 2]
    assert handler.ledger.first("T-01").status == FAILED
    assert handler.ledger.retries("T-01")[0].verification_status == VERIFIED
    # P1 运行记录与 P4 台账编号一致
    node_runs = recorder.get_run("R-FLOW").node_runs
    assert [item.attempt_no for item in node_runs if item.task_id == "T-01"] == [1, 2]


def test_dependency_artifacts_are_seeded_into_downstream_workspace(tmp_path):
    handler = _handler(tmp_path)
    upstream = replace(
        TASK,
        task_id="T-00",
        title="实现任务图数据结构",
        deliverable="任务图数据结构",
        dependencies=(),
        status=TaskStatus.READY,
    )
    handler.execute(upstream, 1)

    downstream = replace(
        TASK, dependencies=("T-00",), status=TaskStatus.READY
    )
    result = handler.execute(downstream, 1)

    workspace = RunWorkspace("R-FLOW", "T-01", 1, tmp_path)
    files = workspace.list_files()
    assert "app/t_00.py" in files
    assert result["dependency_seed"]["copied"] >= 1
    seed = result["dependency_seed"]["sources"][0]
    assert seed["task_id"] == "T-00"
    assert seed["verification_status"] == VERIFIED
    assert "app/t_00.py" in [item["path"] for item in seed["files"]]
    # 上游产物不算本任务产物，但必须出现在工作区里可被 import
    assert workspace.read_text("app/t_00.py")


def test_retry_receives_previous_failure_as_feedback(tmp_path):
    handler = _handler(tmp_path, defects={("T-01", 1): "syntax"})

    first = handler.execute(TASK, 1)
    assert first["verification"]["status"] == "FAILED"

    handler.execute(TASK, 2)

    snapshot = json.loads(
        RunWorkspace("R-FLOW", "T-01", 2, tmp_path).read_text(
            "input-snapshot.json", base="inputs"
        )
    )
    feedback = snapshot["extra"]["feedback"]
    assert "上一次尝试" in feedback
    assert "VERIFICATION_FAILED" in feedback
    assert "compile" in feedback
