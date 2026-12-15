from orchestrator.demo import run_smoke_flow


class DeterministicHandler:
    generator_mode = "test"

    def execute(self, task, attempt_no):
        return {
            "artifact": f"artifacts/{task.task_id}.md",
            "attempt_no": attempt_no,
        }


def test_smoke_flow_connects_graph_schedule_and_run_records():
    report = run_smoke_flow(handler=DeterministicHandler())

    assert report["ordered_task_ids"] == ("T-01", "T-03", "T-02")
    assert report["runnable_task_ids"] == ("T-03", "T-01")
    assert report["executed_task_ids"] == ("T-03", "T-01", "T-02")
    assert report["terminal"] == "COMPLETED"
    assert report["rounds"] == 2
    assert report["run_status"] == "COMPLETED"
    assert report["node_attempts"] == 3
    assert report["event_count"] == 8
    assert set(report["artifacts"]) == {"T-01", "T-02", "T-03"}
    assert report["generator_mode"] == "test"
