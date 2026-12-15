"""Run the classroom projects through the final workflow and export evidence."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from p6.final_workflow import FinalWorkflow, plan_for
from p6.idea_discussion import IdeaDiscussions
from p6.workflow_trials import WorkflowTrials


def wait(get, identity, expected):
    deadline = monotonic() + 12
    while monotonic() < deadline:
        row = get(identity)
        if row["status"] == expected:
            return row
        sleep(.05)
    raise RuntimeError(f"Expected {expected}, last observed {row['status']}: {row.get('error') or identity}")


def verify_review(workflow, run):
    run_id = run["id"]
    start = run["product"]["sha256"]
    attempts = {key: len(node["attempts"]) for key, node in run["nodes"].items()}
    issues = run["review_issues"]
    assert {item["check"] for item in issues} == {"AC-BOUNDARY", "UI-METHOD", "DOC-VERIFY"}
    for issue in issues:
        try:
            workflow.action(run_id, {"operator": "审核", "action": "approve", "comment": "提前签收"})
        except ValueError as error:
            assert "逐条核销" in str(error)
        else:
            raise AssertionError("仍有缺陷时不能签收")
        before = workflow.get(run_id)["product"]["sha256"]
        repaired = workflow.review_issue(run_id, {"id": issue["id"], "action": "repair", "operator": issue["owner"]})
        after = repaired["product"]["sha256"]
        assert {path for path, digest in after.items() if digest != before[path]} == {issue["file"]}
        current = workflow.review_issue(run_id, {"id": issue["id"], "action": "close",
                                                 "operator": "质量验收", "note": "已核对本项复验结果"})
    assert after["acceptance.json"] == start["acceptance.json"]
    assert all(check["passed"] for check in current["review_verification"]["checks"])
    assert attempts == {key: len(node["attempts"]) for key, node in current["nodes"].items()}
    return {"closed": len(issues), "regression_checks": len(current["review_verification"]["checks"]),
            "changed_files": [issue["file"] for issue in issues], "rerun_tasks": 0}


def verify(directory):
    directory.mkdir(parents=True, exist_ok=True)
    summary = {}
    with TemporaryDirectory(prefix="taskflow-classroom-", ignore_cleanup_errors=True) as temporary:
        store = WorkflowTrials(Path(temporary) / "engineering.sqlite3")
        discussion = IdeaDiscussions(store)
        workflow = FinalWorkflow(store)
        for slug, idea, fixture in (
            ("budget", "我想做一个个人记账网页", "code-defect"),
            ("chat", "我想做一个校园聊天工具", "normal"),
            ("ledger", "我想做一个有分类预算、月报和作废流程的个人账本", "code-defect"),
            ("ledger-review", "我想做一个有分类预算、月报和作废流程的个人账本", "review-mixed"),
        ):
            key = discussion.start({"idea": idea, "mode": "local"})["id"]
            wait(discussion.get, key, "AWAITING_APPROVAL")
            draft = discussion.approve(key, {"operator": "需求验收",
                                             "clarification": "零金额必须拒绝" if slug != "chat" else "按会话查看消息"})
            approved = discussion.confirm_design(key, {"operator": "设计验收", "contract": draft["contract"]})
            graph = plan_for({"spec": approved["spec"]})["graph"]
            version = workflow.freeze(graph)
            run_id = workflow.create(version["id"], fixture)["id"]
            if fixture == "code-defect":
                failed = wait(workflow.get, run_id, "FAILED")
                test_node = next(key for key, node in failed["nodes"].items() if node["status"] == "FAILED")
                old = failed["nodes"][test_node]["attempts"][-1]["artifact"]
                action = workflow.rework(run_id, {"mode": "local", "comment": "零金额返回 201，应按设计拒绝"})
                proposal = action["rework_proposal"]
                workflow.rollback(run_id, {"operator": "质量验收", "target": proposal["target"],
                                           "proposal_id": proposal["id"]})
            passed = wait(workflow.get, run_id, "WAITING_APPROVAL")
            review = verify_review(workflow, passed) if fixture == "review-mixed" else None
            if fixture == "code-defect":
                new = passed["nodes"][test_node]["attempts"][-1]["artifact"]
                old_check = next(item for item in old["checks"] if item["acceptance_id"] == "AC-BOUNDARY")
                new_check = next(item for item in new["checks"] if item["acceptance_id"] == "AC-BOUNDARY")
                if (old_check["actual"]["status"], new_check["actual"]["status"]) != (201, 422) or (
                    old_check["input"] != new_check["input"]
                    or old["product_sha256"]["acceptance.json"] != new["product_sha256"]["acceptance.json"]
                    or old["product_sha256"]["rules.py"] == new["product_sha256"]["rules.py"]
                ):
                    raise RuntimeError("Boundary regression did not prove the same test now passes after a code patch")
            workflow.action(run_id, {"operator": "质量验收", "action": "approve", "comment": "已检查验收证据"})
            completed = wait(workflow.get, run_id, "COMPLETED")
            (directory / (slug + ".zip")).write_bytes(workflow.delivery(run_id))
            (directory / (slug + "-discussion.json")).write_text(
                json.dumps(approved, ensure_ascii=False, indent=2), encoding="utf-8",
            )
            summary[slug] = {"idea": idea, "run_id": run_id, "status": completed["status"],
                             "resource": approved["contract"]["resource"], "version_digest": completed["digest"]}
            if review:
                summary[slug]["review"] = review
            if fixture == "code-defect":
                summary[slug]["boundary"] = {"before": 201, "after": 422,
                                             "acceptance_sha256": new["product_sha256"]["acceptance.json"]}
    (directory / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("artifacts/engineering-demo"))
    args = parser.parse_args()
    print(json.dumps(verify(args.output), ensure_ascii=False, indent=2))
