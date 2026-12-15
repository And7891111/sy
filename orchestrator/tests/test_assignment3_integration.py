from orchestrator.assignment3_demo import run_assignment3_demo
from orchestrator.decomposer.decomposer import plan_to_graph
from orchestrator.decomposer.model_gateway import DecompositionPlan


def test_assignment3_demo_runs_the_full_p1_chain():
    summary = run_assignment3_demo()

    assert summary["terminal"] == "COMPLETED"
    assert summary["design_spec"]["handoff_acknowledged_by"] == "pm-p2"
    assert summary["paused_dispatch_count"] == 0
    assert summary["invalid_dependency_blocked"] is True
    assert summary["old_run_dependency"] == ["T-04"]
    assert summary["artifact_references"] == 5
    assert set(summary["gate_decisions"].values()) == {"PASS"}


def test_p2_plan_preserves_conditional_skip_condition():
    plan = DecompositionPlan(
        graph_id="G-SKIP",
        version="1.0",
        tasks=(
            {
                "task_id": "T-01",
                "title": "Optional integration",
                "role": "developer",
                "dependencies": [],
                "skip_condition": "feature.social=false",
            },
        ),
    )

    task = plan_to_graph(plan).tasks[0]

    assert task.skip_condition == "feature.social=false"
