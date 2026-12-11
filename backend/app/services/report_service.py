
"""Professional contract intelligence report exports."""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.human_review.release import ReleasedResult


NAVY = colors.HexColor("#17365D")
SLATE = colors.HexColor("#475569")
LIGHT = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#DCE3EB")
DARK = colors.HexColor("#172033")

GREEN = "#166534"
AMBER = "#92400E"
RED = "#B91C1C"
GRAY = "#64748B"

_BOILERPLATE = frozenset({
    "A potential risk was identified by the configured review rules.",
    "This item was evaluated against the configured policy rules.",
})


class ReportNotReadyError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _clean_text(
    explanation: str | None,
    detail: str | None,
) -> str:
    if explanation and explanation.strip() not in _BOILERPLATE:
        return explanation.strip()
    return (detail or "").strip()


def _safe(value) -> str:
    """Escape document-derived content before ReportLab rendering."""
    if value is None:
        return "Not available"

    text = str(value)
    text = "".join(
        char for char in text
        if char in "\n\t\r" or ord(char) >= 32
    )

    return escape(text).replace("\n", "<br/>")


def _label(value) -> str:
    return str(value).replace("_", " ").title()


def _status_color(value) -> str:
    value = str(value).lower()

    if value in {
        "critical",
        "high",
        "triggered",
        "non_compliant",
        "fail",
        "failed",
    }:
        return RED

    if value in {
        "medium",
        "moderate",
        "needs_review",
        "pass_with_warnings",
    }:
        return AMBER

    if value in {
        "low",
        "compliant",
        "not_triggered",
        "pass",
        "verified",
        "approved",
    }:
        return GREEN

    return GRAY


def _styles() -> dict[str, ParagraphStyle]:
    body = ParagraphStyle(
        "LMBody",
        fontName="Helvetica",
        fontSize=10,
        leading=15,
        textColor=DARK,
        spaceAfter=6,
        splitLongWords=True,
    )

    return {
        "body": body,
        "title": ParagraphStyle(
            "LMTitle",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=25,
            leading=30,
            textColor=NAVY,
            spaceAfter=10,
        ),
        "subtitle": ParagraphStyle(
            "LMSubtitle",
            parent=body,
            fontSize=11,
            leading=16,
            textColor=SLATE,
            spaceAfter=12,
        ),
        "heading": ParagraphStyle(
            "LMHeading",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=14,
            leading=19,
            textColor=NAVY,
            spaceBefore=16,
            spaceAfter=9,
            keepWithNext=True,
        ),
        "finding": ParagraphStyle(
            "LMFinding",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=14,
            spaceBefore=8,
            spaceAfter=3,
            keepWithNext=True,
        ),
        "small": ParagraphStyle(
            "LMSmall",
            parent=body,
            fontSize=8,
            leading=12,
            textColor=SLATE,
        ),
        "bullet": ParagraphStyle(
            "LMBullet",
            parent=body,
            leftIndent=12,
            firstLineIndent=-9,
        ),
        "table_header": ParagraphStyle(
            "LMTableHeader",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=colors.white,
            spaceAfter=0,
        ),
        "table_cell": ParagraphStyle(
            "LMTableCell",
            parent=body,
            fontSize=9,
            leading=13,
            spaceAfter=0,
        ),
        "metric_label": ParagraphStyle(
            "LMMetricLabel",
            parent=body,
            fontSize=8,
            leading=11,
            textColor=SLATE,
            spaceAfter=4,
        ),
        "metric_value": ParagraphStyle(
            "LMMetricValue",
            parent=body,
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=16,
            textColor=NAVY,
            spaceAfter=0,
        ),
    }


def _page_frame(canvas, doc) -> None:
    width, height = A4

    canvas.saveState()

    canvas.setFillColor(NAVY)
    canvas.rect(
        0,
        height - 4 * mm,
        width,
        4 * mm,
        fill=1,
        stroke=0,
    )

    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawString(
        18 * mm,
        height - 13 * mm,
        "LEGALMIND",
    )

    canvas.setFillColor(SLATE)
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(
        width - 18 * mm,
        height - 13 * mm,
        "CONTRACT INTELLIGENCE",
    )

    canvas.setStrokeColor(BORDER)
    canvas.line(
        18 * mm,
        height - 17 * mm,
        width - 18 * mm,
        height - 17 * mm,
    )

    canvas.line(
        18 * mm,
        15 * mm,
        width - 18 * mm,
        15 * mm,
    )

    canvas.setFont("Helvetica", 8)
    canvas.drawString(
        18 * mm,
        10 * mm,
        "Confidential | LegalMind analysis",
    )

    canvas.drawRightString(
        width - 18 * mm,
        10 * mm,
        f"Page {doc.page}",
    )

    canvas.restoreState()


def _table(
    headers,
    rows,
    widths,
    styles,
) -> Table:
    data = [
        [
            Paragraph(_safe(item), styles["table_header"])
            for item in headers
        ]
    ]

    for row in rows:
        data.append([
            Paragraph(_safe(item), styles["table_cell"])
            for item in row
        ])

    table = Table(
        data,
        colWidths=widths,
        repeatRows=1,
        hAlign="LEFT",
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, LIGHT]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, BORDER),
    ]))

    return table


def _metric_cards(metrics, width, styles) -> Table:
    cells = []

    for label, value, color in metrics:
        cells.append([
            Paragraph(
                _safe(label),
                styles["metric_label"],
            ),
            Paragraph(
                f'<font color="{color}">{_safe(value)}</font>',
                styles["metric_value"],
            ),
        ])

    table = Table(
        [cells],
        colWidths=[width / len(cells)] * len(cells),
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
    ]))

    return table


class ReportService:
    """Render released analysis results without inventing findings."""

    def ensure_released(
        self,
        released: ReleasedResult | None,
    ) -> ReleasedResult:
        if released is None:
            raise ReportNotReadyError(
                404, "Job not found"
            )

        if released.workflow != "full_analysis":
            raise ReportNotReadyError(
                400,
                "Reports are only available for full_analysis jobs",
            )

        if released.status != "released":
            raise ReportNotReadyError(
                409,
                released.notice or "Report is not released yet",
            )

        if released.summary is None:
            raise ReportNotReadyError(
                404,
                "Summary report is missing for this job",
            )

        return released

    def to_markdown(
        self,
        released: ReleasedResult,
        *,
        compliance=None,
        risks=None,
    ) -> str:
        checked = self.ensure_released(released)
        summary = checked.summary

        parts = [
            "# Contract Intelligence Report",
            f"## Overall Summary\n{summary.overview}",
        ]

        if summary.key_facts:
            parts.append(
                "## Key Contract Facts\n"
                + "\n".join(
                    f"- {fact}"
                    for fact in summary.key_facts
                )
            )

        if risks is not None:
            lines = [
                "## Risk Assessment "
                f"(Overall: {risks.score.level.replace('_', ' ').upper()}, "
                f"{risks.score.total_points} pts)"
            ]

            for finding in risks.findings:
                detail = _clean_text(
                    getattr(finding, "explanation", None),
                    finding.detail,
                )

                lines.append(
                    f"- **{finding.rule_name}** "
                    f"({finding.severity}, "
                    f"{finding.outcome.replace('_', ' ')}): "
                    f"{detail}"
                )

            for candidate in risks.candidates:
                lines.append(
                    f"- **{candidate.title}** "
                    f"({candidate.category}, suggested): "
                    f"{candidate.description}"
                )

            parts.append("\n".join(lines))

        if compliance is not None:
            lines = ["## Compliance Checks"]

            for finding in compliance.findings:
                detail = _clean_text(
                    getattr(finding, "explanation", None),
                    finding.detail,
                )

                lines.append(
                    f"- **{finding.rule_name}** "
                    f"({finding.status.replace('_', ' ')}): "
                    f"{detail}"
                )

            parts.append("\n".join(lines))

        recommendations = ["## Recommendations"]

        for rec in checked.recommendations:
            recommendations.append(f"- {rec.text}")

        if checked.orchestration:
            for ref in checked.orchestration.legal_references:
                page = (
                    f" (p. {ref.page_number})"
                    if ref.page_number else ""
                )

                recommendations.append(
                    f"- Statutory reference: "
                    f"{ref.source_title}{page}"
                )

        if len(recommendations) > 1:
            parts.append("\n".join(recommendations))

        if summary.could_not_confirm:
            parts.append(
                "## Items Requiring Further Confirmation\n"
                + "\n".join(
                    f"- {item}"
                    for item in summary.could_not_confirm
                )
            )

        parts.append(
            "## Human Review\n"
            + (
                "Human reviewed."
                if checked.reviewed
                else "Released without human review."
            )
        )

        if checked.reviewer_note:
            parts.append(
                f"Reviewer note: {checked.reviewer_note}"
            )

        if checked.warnings:
            parts.append(
                "## Analysis Limitations\n"
                + "\n".join(
                    f"- {warning}"
                    for warning in checked.warnings
                )
            )

        parts.append(
            f"## Disclaimer\n{summary.disclaimer}"
        )

        return "\n\n".join(parts).strip() + "\n"

    def to_pdf(
        self,
        released: ReleasedResult,
        *,
        document_name: str | None = None,
        compliance=None,
        risks=None,
    ) -> bytes:
        checked = self.ensure_released(released)
        summary = checked.summary
        orchestration = checked.orchestration

        buf = BytesIO()
        styles = _styles()

        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=24 * mm,
            bottomMargin=22 * mm,
            title="LegalMind Contract Intelligence Report",
            author="LegalMind",
            subject="Evidence-grounded contract analysis",
        )

        story = []
        width = doc.width
        section_number = 0

        def heading(text):
            nonlocal section_number
            section_number += 1

            story.append(Paragraph(
                f"{section_number:02d} / {_safe(text)}",
                styles["heading"],
            ))

        def body(text):
            story.append(
                Paragraph(_safe(text), styles["body"])
            )

        def bullet(text):
            story.append(Paragraph(
                f"&bull; {_safe(text)}",
                styles["bullet"],
            ))

        def finding(title, status, detail, action=None):
            color = _status_color(status)

            story.append(Paragraph(
                f"{_safe(title)}"
                f' &nbsp; <font color="{color}">'
                f"[{_safe(_label(status))}]</font>",
                styles["finding"],
            ))

            body(detail or "No additional detail available.")

            if action:
                story.append(Paragraph(
                    f"<b>Recommended action:</b> {_safe(action)}",
                    styles["body"],
                ))

        # Report identity.
        story.append(Paragraph(
            "CONTRACT INTELLIGENCE REPORT",
            styles["small"],
        ))

        story.append(Paragraph(
            "Contract Analysis Report",
            styles["title"],
        ))

        story.append(Paragraph(
            _safe(document_name or "Contract document"),
            styles["subtitle"],
        ))

        generated = datetime.now(timezone.utc).strftime(
            "%d %B %Y, %H:%M UTC"
        )

        story.append(Paragraph(
            f"Report ID: {_safe(checked.job_id)}"
            f"<br/>Generated: {_safe(generated)}",
            styles["small"],
        ))

        story.append(Spacer(1, 8))

        # Executive metrics.
        risk_level = (
            risks.score.level
            if risks is not None
            else "not_assessed"
        )

        risk_value = (
            f"{_label(risk_level)} / {risks.score.total_points} pts"
            if risks is not None
            else "Not assessed"
        )

        verification = (
            orchestration.verification
            if orchestration
            else None
        )

        verification_value = (
            _label(verification.result)
            if verification
            else "Not available"
        )

        story.append(_metric_cards(
            [
                (
                    "RISK ASSESSMENT",
                    risk_value,
                    _status_color(risk_level),
                ),
                (
                    "VERIFICATION",
                    verification_value,
                    _status_color(
                        verification.result
                        if verification else ""
                    ),
                ),
                (
                    "HUMAN REVIEW",
                    "Reviewed" if checked.reviewed
                    else "Not required",
                    GREEN if checked.reviewed else GRAY,
                ),
            ],
            width,
            styles,
        ))

        # Executive summary.
        heading("Executive Summary")
        body(summary.overview)

        # Contract facts.
        heading("Key Contract Facts")

        if summary.key_facts:
            for fact in summary.key_facts:
                bullet(fact)
        else:
            body("No verified contract facts are available.")

        # Risk assessment.
        heading("Risk Assessment")

        if risks is None:
            body("Risk assessment is not available.")
        else:
            body(
                f"Overall risk: {_label(risks.score.level)}. "
                f"Total risk points: {risks.score.total_points}."
            )

            counts = {}

            for item in risks.findings:
                counts[item.outcome] = (
                    counts.get(item.outcome, 0) + 1
                )

            if counts:
                story.append(_table(
                    ["Assessment outcome", "Findings"],
                    [
                        (_label(key), value)
                        for key, value in sorted(counts.items())
                    ],
                    [width * 0.75, width * 0.25],
                    styles,
                ))

            for item in risks.findings:
                finding(
                    f"{item.rule_name} | Severity: {_label(item.severity)}",
                    item.outcome,
                    _clean_text(
                        getattr(item, "explanation", None),
                        item.detail,
                    ),
                    getattr(item, "recommended_action", None),
                )

            if risks.candidates:
                story.append(Paragraph(
                    "Additional suggested risks",
                    styles["finding"],
                ))

                body(
                    "These observations are advisory and are "
                    "not included in the configured rule score."
                )

                for item in risks.candidates:
                    finding(
                        item.title,
                        "suggested",
                        item.description,
                    )

        # Compliance.
        heading("Compliance Checks")

        if compliance is None:
            body("Compliance assessment is not available.")
        else:
            if compliance.status_counts:
                story.append(_table(
                    ["Compliance status", "Findings"],
                    [
                        (_label(key), value)
                        for key, value in sorted(
                            compliance.status_counts.items()
                        )
                    ],
                    [width * 0.75, width * 0.25],
                    styles,
                ))

            for item in compliance.findings:
                finding(
                    item.rule_name,
                    item.status,
                    _clean_text(
                        getattr(item, "explanation", None),
                        item.detail,
                    ),
                    getattr(item, "recommended_action", None),
                )

            body(
                "These checks reflect the configured policy "
                "rules. They do not establish comprehensive "
                "legal or regulatory compliance."
            )

        # Evidence verification.
        heading("Evidence Verification")

        if verification:
            story.append(_table(
                ["Verification measure", "Result"],
                [
                    ("Overall result", _label(verification.result)),
                    (
                        "Semantic verification",
                        "Performed" if verification.semantic_checked
                        else "Not performed",
                    ),
                    (
                        "Withheld findings",
                        verification.withheld_count,
                    ),
                    *[
                        (_label(key), value)
                        for key, value in sorted(
                            verification.counts.items()
                        )
                    ],
                ],
                [width * 0.65, width * 0.35],
                styles,
            ))

            if verification.issue_codes:
                body("Recorded verification issues:")

                for code in verification.issue_codes:
                    bullet(_label(code))
        else:
            body("Verification metadata is not available.")

        if summary.could_not_confirm:
            story.append(Paragraph(
                "Items requiring further confirmation",
                styles["finding"],
            ))

            for item in summary.could_not_confirm:
                bullet(item)

        # Recommendations.
        heading("Recommendations")

        if checked.recommendations:
            for rec in checked.recommendations:
                bullet(rec.text)
        else:
            body("No additional recommendations were recorded.")

        # Statutory references.
        heading("Legal and Statutory References")

        references = (
            orchestration.legal_references
            if orchestration else []
        )

        if references:
            body(
                "The following sources were retrieved during "
                "legal research. Retrieval alone does not "
                "establish applicability to every finding."
            )

            for ref in references:
                page = (
                    f" | Page {ref.page_number}"
                    if ref.page_number else ""
                )

                story.append(Paragraph(
                    f"<b>{_safe(ref.source_title)}</b>"
                    f"{_safe(page)}",
                    styles["body"],
                ))

                if ref.source_url:
                    story.append(Paragraph(
                        _safe(ref.source_url),
                        styles["small"],
                    ))
        else:
            body("No statutory references were recorded.")

        # Human-review governance.
        heading("Human Review and Governance")

        body(
            "Human review completed."
            if checked.reviewed
            else "Released without a required human review."
        )

        body(
            f"Overview source: {_label(summary.overview_source)}."
        )

        if checked.reviewer_note:
            story.append(Paragraph(
                "<b>Reviewer note:</b> "
                + _safe(checked.reviewer_note),
                styles["body"],
            ))

        # Orchestration metrics.
        heading("Analysis Metadata")

        if orchestration:
            story.append(_table(
                ["Measure", "Recorded value"],
                [
                    (
                        "Analysis duration",
                        f"{orchestration.duration_ms / 1000:.2f} seconds",
                    ),
                    ("LLM calls", orchestration.total_llm_calls),
                    ("Total tokens", orchestration.total_tokens),
                    (
                        "Estimated model cost",
                        f"USD {orchestration.estimated_cost_usd:.6f}",
                    ),
                    ("Guardrail blocks", orchestration.guardrail_blocks),
                    ("Guardrail flags", orchestration.guardrail_flags),
                ],
                [width * 0.60, width * 0.40],
                styles,
            ))

            if orchestration.steps:
                story.append(Spacer(1, 10))

                story.append(_table(
                    ["Agent", "Status", "Seconds", "Tokens"],
                    [
                        (
                            _label(step.agent),
                            _label(step.status),
                            f"{step.duration_ms / 1000:.2f}",
                            step.tokens,
                        )
                        for step in orchestration.steps
                    ],
                    [
                        width * 0.43,
                        width * 0.19,
                        width * 0.19,
                        width * 0.19,
                    ],
                    styles,
                ))
        else:
            body("Orchestration metadata is not available.")

        # Limitations.
        heading("Limitations and Disclaimer")

        for warning in checked.warnings:
            bullet(warning)

        body(summary.disclaimer)

        story.append(Paragraph(
            "This report is an automated contract analysis "
            "and should not replace independent professional "
            "legal judgment.",
            styles["small"],
        ))

        doc.build(
            story,
            onFirstPage=_page_frame,
            onLaterPages=_page_frame,
        )

        return buf.getvalue()
