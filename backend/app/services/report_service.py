"""Builds exportable Markdown and PDF contract reports from released analysis results."""

from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from app.human_review.release import ReleasedResult

_BOILERPLATE = frozenset({
    "A potential risk was identified by the configured review rules.",
    "This item was evaluated against the configured policy rules.",
})


class ReportNotReadyError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _clean_text(explanation: str | None, detail: str | None) -> str:
    if explanation and explanation.strip() not in _BOILERPLATE:
        return explanation.strip()
    return (detail or "").strip()


class ReportService:
    def ensure_released(self, released: ReleasedResult | None) -> ReleasedResult:
        if released is None:
            raise ReportNotReadyError(404, "Job not found")
        if released.workflow != "full_analysis":
            raise ReportNotReadyError(400, "Reports are only available for full_analysis jobs")
        if released.status != "released":
            raise ReportNotReadyError(409, released.notice or "Report is not released yet")
        if released.summary is None:
            raise ReportNotReadyError(404, "Summary report is missing for this job")
        return released

    def to_markdown(self, released: ReleasedResult, *, compliance=None, risks=None) -> str:
        checked = self.ensure_released(released)
        parts: list[str] = ["# Contract Intelligence Report", f"## Overall Summary\n{checked.summary.overview}"]

        if checked.summary.key_facts:
            facts = "\n".join(f"- {f}" for f in checked.summary.key_facts[:10])
            parts.append(f"## Key Contract Facts\n{facts}")

        if risks is not None:
            risk_lines = [
                f"## Risk Assessment (Overall: {risks.score.level.replace('_', ' ').upper()}, {risks.score.total_points} pts)"
            ]
            for f in risks.findings:
                text = _clean_text(getattr(f, "explanation", None), f.detail)
                risk_lines.append(f"- **{f.rule_name}** ({f.severity}, {f.outcome.replace('_', ' ')}): {text}")
            for c in getattr(risks, "candidates", []):
                risk_lines.append(f"- **{c.title}** ({c.category}, suggested): {c.description}")
            parts.append("\n".join(risk_lines))

        if compliance is not None:
            comp_lines = ["## Compliance Checks"]
            for f in compliance.findings:
                text = _clean_text(getattr(f, "explanation", None), f.detail)
                comp_lines.append(f"- **{f.rule_name}** ({f.status.replace('_', ' ')}): {text}")
            parts.append("\n".join(comp_lines))

        rec_lines = ["## Recommendations"]
        for rec in checked.recommendations:
            rec_lines.append(f"- {rec.text}")
        for ref in checked.orchestration.legal_references if checked.orchestration else []:
            page = f" (p. {ref.page_number})" if ref.page_number else ""
            rec_lines.append(f"- Statutory reference: {ref.source_title}{page}")
        if len(rec_lines) > 1:
            parts.append("\n".join(rec_lines))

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
        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("LMTitle", parent=styles["Heading1"], fontSize=16, spaceAfter=6)
        h2_style = ParagraphStyle("LMH2", parent=styles["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4)
        body_style = ParagraphStyle("LMBody", parent=styles["Normal"], fontSize=10, leading=14, spaceAfter=4)
        bullet_style = ParagraphStyle("LMBullet", parent=body_style, leftIndent=12)

        story = [Paragraph(escape(document_name or "LegalMind Contract Analysis Report"), title_style)]
        story.append(Spacer(1, 4))

        story.append(Paragraph("Overall Summary", h2_style))
        story.append(Paragraph(escape(checked.summary.overview), body_style))

        if checked.summary.key_facts:
            story.append(Paragraph("Key Contract Facts", h2_style))
            for fact in checked.summary.key_facts[:10]:
                story.append(Paragraph(f"&bull; {escape(fact)}", bullet_style))

        if risks is not None:
            level = risks.score.level.replace("_", " ").upper()
            story.append(Paragraph(f"Contract Risks (Overall: {level}, {risks.score.total_points} pts)", h2_style))
            for f in risks.findings:
                text = _clean_text(getattr(f, "explanation", None), f.detail)
                line = f"<b>{escape(f.rule_name)}</b> ({escape(f.severity)}, {escape(f.outcome.replace('_', ' '))}): {escape(text)}"
                story.append(Paragraph(f"&bull; {line}", bullet_style))
            for c in getattr(risks, "candidates", []):
                line = f"<b>{escape(c.title)}</b> ({escape(c.category)}): {escape(c.description)}"
                story.append(Paragraph(f"&bull; {line}", bullet_style))

        if compliance is not None:
            story.append(Paragraph("Compliance Checks", h2_style))
            for f in compliance.findings:
                text = _clean_text(getattr(f, "explanation", None), f.detail)
                line = f"<b>{escape(f.rule_name)}</b> ({escape(f.status.replace('_', ' '))}): {escape(text)}"
                story.append(Paragraph(f"&bull; {line}", bullet_style))

        rec_items = [r.text for r in checked.recommendations]
        if checked.orchestration and checked.orchestration.legal_references:
            for ref in checked.orchestration.legal_references:
                pg = f" (p. {ref.page_number})" if ref.page_number else ""
                rec_items.append(f"Knowledge Base Reference: {ref.source_title}{pg}")

        if rec_items:
            story.append(Paragraph("Recommendations", h2_style))
            for item in rec_items:
                story.append(Paragraph(f"&bull; {escape(item)}", bullet_style))

        doc.build(story)
        return buf.getvalue()