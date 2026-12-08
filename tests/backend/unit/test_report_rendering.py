from app.agents.summary.agent import (
    _overview_for_report,
    render_markdown,
)
from app.agents.summary.schemas import SummaryLine, SummaryReport
from app.orchestration.workflow import _reader_facing_warnings


def make_summary():
    return SummaryReport(
        document_id="d1",
        status="ok",
        verification_result="pass",
        overview="The agreement has a 30-day notice period [E1].",
        overview_source="model",
        key_facts=[
            SummaryLine(
                text="Non-renewal notice: 30 days",
                citations=["E1 p.3"],
            )
        ],
        compliance=[],
        risk=None,
        suggestions=[],
        could_not_confirm=[],
        disclaimer="Automated analysis, not legal advice.",
        markdown="",
    )


def test_overview_uses_page_reference_instead_of_evidence_label():
    report = make_summary()

    overview = _overview_for_report(report)

    assert "[E1]" not in overview
    assert "Page 3" in overview


def test_overview_does_not_invent_page_for_unknown_citation():
    report = make_summary()
    report.overview = "The agreement contains this provision [E9]."

    overview = _overview_for_report(report)

    assert "[E9]" not in overview
    assert "Page" not in overview


def test_rendered_markdown_does_not_expose_evidence_labels():
    report = make_summary()

    markdown = render_markdown(report)

    assert "[E1]" not in markdown
    assert "Page 3" in markdown


def test_reader_warnings_keep_actionable_messages_only():
    warnings = [
        "Recommendations could not be generated",
        "2 retrieved passage(s) were withheld as suspicious and not used",
        "Output guardrail flagged 3 item(s) for review",
        "2 suggested risk(s) were dropped by an automated safety check",
    ]

    messages = _reader_facing_warnings(warnings)

    assert "Recommendations could not be generated for this document." in messages
    assert any("excluded" in message for message in messages)
    assert all("guardrail" not in message.lower() for message in messages)
    assert all("dropped" not in message.lower() for message in messages)