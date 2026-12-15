"""P5-18：报告模块（flowchart / run_report）基础单元测试。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from orchestrator.report.flowchart import (
    build_mermaid_markdown,
    write_mermaid_flowchart,
)
from orchestrator.report.run_report import (
    ReportDataError,
    build_report,
    generate_report,
    write_report,
)


class StubGraph:
    """只提供 P1 冻结接口 to_mermaid() 的最小图桩。"""

    def __init__(self, source: str) -> None:
        self._source = source

    def to_mermaid(self) -> str:
        return self._source


def _run_and_events() -> tuple[SimpleNamespace, list[SimpleNamespace]]:
    run = SimpleNamespace(
        run_id="R-TEST",
        graph_id="G-TEST",
        graph_version="1.0",
        status="COMPLETED",
        created_at="2026-11-24T00:00:00.000Z",
        finished_at="2026-11-24T00:00:05.000Z",
        node_runs=[
            SimpleNamespace(
                run_id="R-TEST",
                task_id="T-01",
                attempt_no=1,
                input_snapshot={"spec": "demo"},
                started_at="2026-11-24T00:00:01.000Z",
                outcome="SUCCEEDED",
                finished_at="2026-11-24T00:00:04.000Z",
                result={"artifact": "artifacts/docs/api.md"},
                error=None,
            )
        ],
    )
    events = [
        SimpleNamespace(
            event_id="R-TEST-000001",
            run_id="R-TEST",
            sequence=1,
            event_type="RUN_STARTED",
            timestamp="2026-11-24T00:00:00.000Z",
            task_id=None,
            payload={"graph_id": "G-TEST"},
        ),
        SimpleNamespace(
            event_id="R-TEST-000002",
            run_id="R-TEST",
            sequence=2,
            event_type="RUN_COMPLETED",
            timestamp="2026-11-24T00:00:05.000Z",
            task_id=None,
            payload={},
        ),
    ]
    return run, events


def test_build_mermaid_markdown_wraps_raw_source() -> None:
    source = 'flowchart LR\n    N0["T-01<br/>READY"]\n'

    markdown = build_mermaid_markdown(source)

    assert markdown.startswith("# Task DAG\n\n```mermaid\n")
    assert source in markdown
    assert markdown.endswith("```\n")


def test_build_mermaid_markdown_rejects_empty_source() -> None:
    with pytest.raises(ValueError):
        build_mermaid_markdown("")


def test_write_mermaid_flowchart_creates_markdown_file(tmp_path) -> None:
    source = "%% graph: G-TEST@1.0\nflowchart LR\n"
    target = tmp_path / "nested" / "flowchart.md"

    result = write_mermaid_flowchart(StubGraph(source), target)

    assert result == target
    content = target.read_text(encoding="utf-8")
    assert "```mermaid" in content
    assert "flowchart LR" in content


def test_build_report_contains_six_sections() -> None:
    run, events = _run_and_events()

    markdown = build_report(run, events)

    for section in range(1, 7):
        assert f"## {section}." in markdown
    assert "R-TEST" in markdown
    assert "RUN_STARTED" in markdown


def test_build_report_rejects_missing_run() -> None:
    with pytest.raises(ReportDataError):
        build_report(None, [])


def test_write_report_exports_to_requested_path(tmp_path) -> None:
    run, events = _run_and_events()
    markdown = build_report(run, events)
    target = tmp_path / "report.md"

    result = write_report(markdown, target)

    assert result == target
    assert target.read_text(encoding="utf-8") == markdown


def test_generate_report_prints_and_exports(tmp_path, capsys) -> None:
    run, events = _run_and_events()
    target = tmp_path / "generated.md"

    markdown, exported = generate_report(
        run, events, export=True, output=target, to_console=True
    )

    assert exported == target
    assert "R-TEST" in markdown
    assert "R-TEST" in capsys.readouterr().out
