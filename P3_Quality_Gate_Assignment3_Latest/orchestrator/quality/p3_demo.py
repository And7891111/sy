"""Run the P3 requirement/preflight demonstration without inventing test passes."""
import argparse
import json
from pathlib import Path
from uuid import uuid4

from orchestrator.core.events import EventJournal
from orchestrator.decomposer.model_gateway import ModelGateway
from orchestrator.decomposer.service import ProductWorkflowService
from orchestrator.quality.service import QualityHistory, QualityService


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("idea")
    parser.add_argument("--db", default="artifacts/p3-quality.sqlite")
    parser.add_argument("--real", action="store_true", help="Use configured P2 model gateway")
    args = parser.parse_args()
    gateway = ModelGateway() if args.real else ModelGateway(api_key="")
    product = ProductWorkflowService(gateway=gateway)
    result = product.run_from_idea(args.idea, operator="demo-operator")
    path = Path(args.db)
    path.parent.mkdir(parents=True, exist_ok=True)
    run_id = f"P3-{uuid4().hex[:10]}"
    history = QualityHistory(path)
    quality = QualityService(history, EventJournal())
    quality.requirements(run_id, result.session.prd)
    graph = quality.preflight(run_id, result.session.prd, result.planning)
    print(json.dumps({"run_id": run_id, "planning_mode": result.decomposition.mode,
                      "approved": graph is not None, "history": history.list(run_id),
                      "mermaid": graph.to_mermaid() if graph else None,
                      "note": "Preflight only; actual artifacts and tests are not executed."},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
