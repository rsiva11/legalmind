
"""Enterprise contract intelligence report exports.

Reports are generated from released, verification-filtered analysis results.
Rendering does not invoke an LLM, modify findings, or bypass human review.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.agents.summary.schemas import SummaryLine
from app.agents.summary.risk_presentation import (
    risk_title, risk_outcome, risk_reason, reader_risk_gap, reader_risk_line,
)
from app.human_review.release import ReleasedResult


# ---------------------------------------------------------------------------
# Report configuration
# ---------------------------------------------------------------------------

NAVY = colors.HexColor("#142D4E")
DARK = colors.HexColor("#172033")
SLATE = colors.HexColor("#475569")
MUTED = colors.HexColor("#64748B")
LIGHT = colors.HexColor("#F4F7FA")
BORDER = colors.HexColor("#DCE3EB")
WHITE = colors.white

GREEN = "#166534"
AMBER = "#92400E"
RED = "#B91C1C"
GRAY = "#64748B"

FONT_REGULAR = "LMRegular"
FONT_BOLD = "LMBold"
FONT_ITALIC = "LMItalic"
FONT_BOLD_ITALIC = "LMBoldItalic"

COMMERCIAL_FIELDS = (
    "Effective date:",
    "Term or expiry:",
    "Termination notice:",
    "Breach cure period:",
    "Non-renewal notice:",
    "Payment terms:",
    "Governing law:",
)

PAGE_PATTERN = re.compile(r"\bp\.(\d+)\b", re.IGNORECASE)

PUNCTUATION_MAP = str.maketrans({
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u00a0": " ",
    "\u202f": " ",
    "\u00ad": "",
    "\u200b": "",
    "\ufeff": "",
    "\u20b9": "INR ",
})

DISCLAIMER = (
    "This report is an automated, evidence-based assessment of the "
    "available contract text. It is not a legal opinion, certification "
    "of compliance, or guarantee of enforceability. A qualified legal "
    "professional should review material contractual decisions."
)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class ReportNotReadyError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


# ---------------------------------------------------------------------------
# Fonts and text safety
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _register_fonts() -> None:
    """Register embedded fonts independent of operating-system fonts."""

    custom_directory = (
        Path(__file__).resolve().parents[1]
        / "assets"
        / "fonts"
    )

    bundled_directory = (
        Path(reportlab.__file__).resolve().parent / "fonts"
    )

    custom_fonts = {
        FONT_REGULAR: "DejaVuSans.ttf",
        FONT_BOLD: "DejaVuSans-Bold.ttf",
        FONT_ITALIC: "DejaVuSans-Oblique.ttf",
        FONT_BOLD_ITALIC: "DejaVuSans-BoldOblique.ttf",
    }

    bundled_fonts = {
        FONT_REGULAR: "Vera.ttf",
        FONT_BOLD: "VeraBd.ttf",
        FONT_ITALIC: "VeraIt.ttf",
        FONT_BOLD_ITALIC: "VeraBI.ttf",
    }

    if all(
        (custom_directory / filename).is_file()
        for filename in custom_fonts.values()
    ):
        directory = custom_directory
        font_files = custom_fonts
    else:
        directory = bundled_directory
        font_files = bundled_fonts

    for name, filename in font_files.items():
        pdfmetrics.registerFont(
            TTFont(name, str(directory / filename))
        )

    pdfmetrics.registerFontFamily(
        FONT_REGULAR,
        normal=FONT_REGULAR,
        bold=FONT_BOLD,
        italic=FONT_ITALIC,
        boldItalic=FONT_BOLD_ITALIC,
    )


def _plain(value) -> str:
    if value is None:
        return ""

    if isinstance(value, SummaryLine):
        value = value.text

    text = unicodedata.normalize("NFC", str(value))

    return "".join(
        char
        for char in text
        if char in "\n\t\r"
        or unicodedata.category(char) not in {
            "Cc", "Cs", "Cf"
        }
    ).strip()


def _pdf_text(value) -> str:
    """Escape all external content before passing it to ReportLab."""

    text = _plain(value).translate(PUNCTUATION_MAP)

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\t", "    ")

    return escape(text or "Not available").replace(
        "\n", "<br/>"
    )


def _markdown_text(value) -> str:
    """Prevent external text from becoming executable HTML or markup."""

    text = _plain(value)

    text = (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )

    text = re.sub(
        r"([\\`*_{}\[\]()#!|~])",
        r"\\\1",
        text,
    )

    return text.replace("\n", " ")


def _label(value) -> str:
    return _plain(value).replace("_", " ").title()


def _unique_text(values) -> list[str]:
    result = []
    seen = set()

    for value in values:
        text = _plain(value)

        if not text:
            continue

        key = " ".join(text.split()).casefold()

        if key not in seen:
            seen.add(key)
            result.append(text)

    return result


def _unique_lines(
    values: list[SummaryLine],
) -> list[SummaryLine]:
    """Deduplicate content while retaining every evidence reference."""

    unique: dict[str, SummaryLine] = {}

    for line in values:
        text = _plain(line.text)

        if not text:
            continue

        key = " ".join(text.split()).casefold()

        if key not in unique:
            unique[key] = SummaryLine(
                text=text,
                citations=_unique_text(line.citations),
            )
            continue

        existing = unique[key]

        unique[key] = existing.model_copy(
            update={
                "citations": _unique_text(
                    existing.citations + line.citations
                )
            }
        )

    return list(unique.values())


def _evidence_text(line: SummaryLine) -> str:
    citations = _unique_text(line.citations)

    if not citations:
        return "Evidence reference not recorded."

    pages = sorted({
        int(match.group(1))
        for citation in citations
        for match in PAGE_PATTERN.finditer(citation)
    })

    references = "; ".join(citations)

    if pages:
        page_label = "Page" if len(pages) == 1 else "Pages"

        return (
            f"{page_label} "
            + ", ".join(str(page) for page in pages)
            + f" | Evidence: {references}"
        )

    return f"Evidence: {references}"


def _status_color(value) -> str:
    value = _plain(value).lower()

    if value in {
        "critical",
        "high",
        "non_compliant",
        "fail",
        "failed",
        "unverified",
        "triggered",
    }:
        return RED

    if value in {
        "medium",
        "moderate",
        "needs_review",
        "unassessed",
        "incomplete",
        "ok_with_gaps",
        "pass_with_warnings",
        "not_found",
    }:
        return AMBER

    if value in {
        "low",
        "compliant",
        "pass",
        "verified",
        "approved",
        "ok",
        "complete",
    }:
        return GREEN

    return GRAY


# ---------------------------------------------------------------------------
# Released report projection
# ---------------------------------------------------------------------------

def _group_facts(lines: list[SummaryLine]):
    groups = {
        "Contracting Parties": [],
        "Commercial and Legal Terms": [],
        "Material Contract Provisions": [],
        "Responsibilities and Obligations": [],
        "Other Contract Information": [],
    }

    for line in _unique_lines(lines):
        text = line.text

        if text.startswith("Party:"):
            groups["Contracting Parties"].append(line)

        elif text.startswith(COMMERCIAL_FIELDS):
            groups["Commercial and Legal Terms"].append(line)

        elif text.startswith("Obligation of "):
            groups["Responsibilities and Obligations"].append(line)

        elif " clause:" in text:
            groups["Material Contract Provisions"].append(line)

        else:
            groups["Other Contract Information"].append(line)

    return groups


def _has_verified_findings(summary) -> bool:
    return (
        summary.status != "unverified"
        and summary.verification_result != "fail"
    )


def _risk_headline(summary) -> tuple[str, str]:
    if not _has_verified_findings(summary):
        return "Not verified", RED

    risk = summary.risk

    if risk is None:
        return "Not assessed", GRAY

    if risk.level == "not_assessed":
        return "Not assessed", AMBER

    if not risk.complete:
        return "Incomplete", AMBER

    return _label(risk.level), _status_color(risk.level)


def _risk_description(summary) -> str:
    if not _has_verified_findings(summary):
        return (
            "A reliable risk assessment cannot be presented because "
            "the analysis did not pass verification."
        )

    risk = summary.risk

    if risk is None:
        return "A risk assessment is not available."

    if risk.level == "not_assessed":
        return (
            "The available information is insufficient to establish "
            "a reliable contract risk level."
        )

    if not risk.complete:
        return (
            f"The assessed rules produced a minimum recorded risk "
            f"level of {_label(risk.level).lower()}, with "
            f"{risk.total_points} risk points and "
            f"{risk.coverage:.0%} assessment coverage. "
            "Unassessed provisions may introduce additional risks. "
            "This result must not be interpreted as an overall "
            "low-risk or safe-contract determination."
        )

    return (
        f"The configured risk rules produced a "
        f"{_label(risk.level).lower()} risk classification, "
        f"with {risk.total_points} recorded risk points. "
        "This classification applies to the configured assessment "
        "rules and is not a comprehensive legal risk opinion."
    )


def _compliance_description(summary) -> str:
    if not _has_verified_findings(summary):
        return (
            "Compliance conclusions are unavailable because "
            "the analysis did not pass verification."
        )

    lines = _unique_lines(summary.compliance)

    if not lines:
        return (
            "No verified compliance conclusions are available. "
            "This does not establish either compliance or "
            "non-compliance."
        )

    met = sum(
        line.text.startswith("Met:")
        for line in lines
    )

    not_met = sum(
        line.text.startswith("Not met:")
        for line in lines
    )

    other = len(lines) - met - not_met

    result = (
        f"The released assessment contains {met} policy check(s) "
        f"recorded as met and {not_met} recorded as not met."
    )

    if other:
        result += (
            f" A further {other} released compliance "
            "observation(s) are provided."
        )

    return (
        result
        + " These results relate only to the configured policy "
        "rules and do not certify statutory compliance."
    )


def _overview_text(summary) -> str:
    """Resolve known evidence labels without inventing page numbers."""

    if not _has_verified_findings(summary):
        return (
            "The analysis could not be verified. Substantive "
            "contract findings are not presented in this report."
        )

    lines = (
        list(summary.key_facts)
        + list(summary.compliance)
        + list(summary.suggestions)
    )

    if summary.risk is not None:
        lines.extend(summary.risk.lines)

    pages_by_label: dict[str, set[int]] = {}

    for line in lines:
        for citation in line.citations:
            match = re.fullmatch(
                r"(E\d+)\s+p\.(\d+)",
                citation.strip(),
            )

            if match:
                pages_by_label.setdefault(
                    match.group(1), set()
                ).add(int(match.group(2)))

    def replace(match: re.Match) -> str:
        label = match.group(1)
        pages = pages_by_label.get(label)

        if not pages:
            return f"[{label}]"

        return (
            "(Page "
            + ", ".join(str(page) for page in sorted(pages))
            + f"; {label})"
        )

    return re.sub(
        r"\[(E\d+)\]",
        replace,
        _plain(summary.overview),
    )


def _review_status(checked: ReleasedResult) -> str:
    if checked.reviewed:
        return "Human reviewed"

    return "Released without human review"


def _recommendations(checked: ReleasedResult):
    """Avoid exposing substantive recommendations on failed verification."""

    summary = checked.summary

    if not _has_verified_findings(summary):
        return _unique_text([
            rec.text
            for rec in checked.recommendations
            if rec.source == "review"
            and rec.code == "verification_failed"
        ])

    return _unique_text([
        rec.text
        for rec in checked.recommendations
    ])


# ---------------------------------------------------------------------------
# ReportLab typography and components
# ---------------------------------------------------------------------------

def _styles() -> dict[str, ParagraphStyle]:
    _register_fonts()

    body = ParagraphStyle(
        "LMBody",
        fontName=FONT_REGULAR,
        fontSize=9.6,
        leading=15,
        textColor=DARK,
        spaceAfter=7,
        alignment=TA_LEFT,
        splitLongWords=True,
        allowWidows=0,
        allowOrphans=0,
    )

    return {
        "body": body,

        "title": ParagraphStyle(
            "LMTitle",
            parent=body,
            fontName=FONT_BOLD,
            fontSize=26,
            leading=33,
            textColor=NAVY,
            spaceAfter=10,
        ),

        "subtitle": ParagraphStyle(
            "LMSubtitle",
            parent=body,
            fontSize=11,
            leading=17,
            textColor=SLATE,
            spaceAfter=14,
        ),

        "eyebrow": ParagraphStyle(
            "LMEyebrow",
            parent=body,
            fontName=FONT_BOLD,
            fontSize=8,
            leading=12,
            textColor=MUTED,
            spaceAfter=8,
        ),

        "heading": ParagraphStyle(
            "LMHeading",
            parent=body,
            fontName=FONT_BOLD,
            fontSize=15,
            leading=21,
            textColor=NAVY,
            spaceBefore=17,
            spaceAfter=10,
            keepWithNext=True,
        ),

        "subheading": ParagraphStyle(
            "LMSubheading",
            parent=body,
            fontName=FONT_BOLD,
            fontSize=10.5,
            leading=15,
            textColor=NAVY,
            spaceBefore=10,
            spaceAfter=6,
            keepWithNext=True,
        ),

        "small": ParagraphStyle(
            "LMSmall",
            parent=body,
            fontSize=8,
            leading=12,
            textColor=SLATE,
            spaceAfter=5,
        ),

        "evidence": ParagraphStyle(
            "LMEvidence",
            parent=body,
            fontSize=7.8,
            leading=11.5,
            textColor=MUTED,
            leftIndent=11,
            spaceAfter=9,
        ),

        "bullet": ParagraphStyle(
            "LMBullet",
            parent=body,
            leftIndent=11,
            firstLineIndent=-11,
            spaceAfter=7,
        ),

        "table_header": ParagraphStyle(
            "LMTableHeader",
            parent=body,
            fontName=FONT_BOLD,
            fontSize=8.5,
            leading=12,
            textColor=WHITE,
            spaceAfter=0,
        ),

        "table_cell": ParagraphStyle(
            "LMTableCell",
            parent=body,
            fontSize=8.8,
            leading=13,
            spaceAfter=0,
        ),

        "metric_label": ParagraphStyle(
            "LMMetricLabel",
            parent=body,
            fontName=FONT_BOLD,
            fontSize=7.2,
            leading=10,
            textColor=SLATE,
            spaceAfter=6,
        ),

        "metric_value": ParagraphStyle(
            "LMMetricValue",
            parent=body,
            fontName=FONT_BOLD,
            fontSize=12,
            leading=17,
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

    canvas.setFont(FONT_BOLD, 10)
    canvas.drawString(
        18 * mm,
        height - 12 * mm,
        "LEGALMIND",
    )

    canvas.setFillColor(SLATE)
    canvas.setFont(FONT_REGULAR, 7.5)

    canvas.drawRightString(
        width - 18 * mm,
        height - 12 * mm,
        "CONTRACT INTELLIGENCE REPORT",
    )

    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.5)

    canvas.line(
        18 * mm,
        height - 16 * mm,
        width - 18 * mm,
        height - 16 * mm,
    )

    canvas.line(
        18 * mm,
        15 * mm,
        width - 18 * mm,
        15 * mm,
    )

    canvas.setFont(FONT_REGULAR, 7.5)

    canvas.drawString(
        18 * mm,
        10 * mm,
        "Confidential | Authorized recipients only",
    )

    canvas.drawRightString(
        width - 18 * mm,
        10 * mm,
        f"Page {doc.page}",
    )

    canvas.restoreState()


def _table(headers, rows, widths, styles) -> Table:
    data = [
        [
            Paragraph(
                _pdf_text(item),
                styles["table_header"],
            )
            for item in headers
        ]
    ]

    for row in rows:
        data.append([
            Paragraph(
                _pdf_text(item),
                styles["table_cell"],
            )
            for item in row
        ])

    table = Table(
        data,
        colWidths=widths,
        repeatRows=1,
        hAlign="LEFT",
        splitByRow=1,
        splitInRow=1,
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        (
            "ROWBACKGROUNDS",
            (0, 1),
            (-1, -1),
            [WHITE, LIGHT],
        ),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, BORDER),
    ]))

    return table


def _metric_cards(metrics, width, styles) -> Table:
    cells = []

    for label, value, color in metrics:
        cells.append([
            Paragraph(
                _pdf_text(label),
                styles["metric_label"],
            ),
            Paragraph(
                f'<font color="{color}">'
                f"{_pdf_text(value)}</font>",
                styles["metric_value"],
            ),
        ])

    table = Table(
        [cells],
        colWidths=[width / len(cells)] * len(cells),
        hAlign="LEFT",
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
    ]))

    return table


# ---------------------------------------------------------------------------
# Report service
# ---------------------------------------------------------------------------

class ReportService:
    """Generate authorized PDF and Markdown contract reports."""

    def ensure_released(
        self,
        released: ReleasedResult | None,
    ) -> ReleasedResult:
        if released is None:
            raise ReportNotReadyError(
                404,
                "Job not found",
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

    # -----------------------------------------------------------------------
    # Markdown export
    # -----------------------------------------------------------------------

    def to_markdown(
        self,
        released: ReleasedResult,
        *,
        compliance=None,
        risks=None,
    ) -> str:
        checked = self.ensure_released(released)

        summary = checked.summary
        orchestration = checked.orchestration
        verified = _has_verified_findings(summary)

        out: list[str] = [
            "# Contract Intelligence Report",
            "",
            f"**Report ID:** {_markdown_text(checked.job_id)}",
            f"**Review status:** {_review_status(checked)}",
            f"**Analysis status:** {_label(summary.status)}",
            "",
            "## Executive Summary",
            "",
            _markdown_text(_overview_text(summary)),
            "",
            _markdown_text(_risk_description(summary)),
            "",
            _markdown_text(_compliance_description(summary)),
            "",
            "## Key Contract Facts",
            "",
        ]

        def append_lines(lines):
            for line in _unique_lines(lines):
                out.extend([
                    f"- {_markdown_text(line.text)}",
                    f"  - {_markdown_text(_evidence_text(line))}",
                ])

        if verified and summary.key_facts:
            for title, lines in _group_facts(
                summary.key_facts
            ).items():
                if lines:
                    out.extend([f"### {title}", ""])
                    append_lines(lines)
                    out.append("")
        else:
            out.extend([
                "No verified contract facts are available.",
                "",
            ])

        out.extend([
            "## Risk Assessment",
            "",
            _markdown_text(_risk_description(summary)),
            "",
        ])

        if verified and summary.risk is not None:
            risk = summary.risk

            out.extend([
                f"- Recorded level: {_label(risk.level)}",
                f"- Risk points: {risk.total_points}",
                f"- Assessment coverage: {risk.coverage:.0%}",
                (
                    "- Coverage status: Complete"
                    if risk.complete
                    else "- Coverage status: Incomplete"
                ),
                "",
                _markdown_text(risk.note),
                "",
            ])

            append_lines([
                line.model_copy(update={"text": reader_risk_line(line.text)})
                for line in risk.lines
            ])
            rule_outcomes = getattr(risk, "rule_outcomes", None) or []
            if rule_outcomes:
                out.extend(["", "### What we checked in your contract", ""])
                for item in rule_outcomes:
                    text = (
                        f"{risk_title(item.rule_name)}: {risk_outcome(item.outcome)}. "
                        f"{risk_reason(item.reason)} ({item.points} risk points)."
                    )
                    out.append(f"- {_markdown_text(text)}")
                    if item.citations:
                        evidence = ", ".join(item.citations)
                        out.append(f"  - Evidence: {_markdown_text(evidence)}")

        out.extend([
            "",
            "## Compliance Checks",
            "",
            _markdown_text(_compliance_description(summary)),
            "",
        ])

        if verified:
            append_lines(summary.compliance)

        out.extend([
            "",
            "## Evidence Verification",
            "",
            (
                "**Verification result:** "
                + _label(summary.verification_result)
            ),
        ])

        verification = (
            orchestration.verification
            if orchestration else None
        )

        if verification is not None:
            out.extend([
                (
                    "- Semantic verification: "
                    + (
                        "Performed"
                        if verification.semantic_checked
                        else "Not performed"
                    )
                ),
                (
                    "- Withheld findings: "
                    f"{verification.withheld_count}"
                ),
            ])

            for key, count in sorted(
                verification.counts.items()
            ):
                out.append(
                    f"- {_markdown_text(_label(key))}: {count}"
                )

        out.extend([
            "",
            "## Items Requiring Further Confirmation",
            "",
        ])

        gaps = _unique_text([reader_risk_gap(item) for item in summary.could_not_confirm])

        if gaps:
            out.extend(
                f"- {_markdown_text(item)}"
                for item in gaps
            )
        else:
            out.append(
                "No additional unresolved items were recorded."
            )

        if verified and summary.suggestions:
            out.extend([
                "",
                "## Potential Risks Requiring Investigation",
                "",
                "These are advisory observations, not confirmed risks.",
                "",
            ])

            append_lines(summary.suggestions)

        out.extend(["", "## Recommendations", ""])

        recommendations = _recommendations(checked)

        if recommendations:
            out.extend(
                f"- {_markdown_text(item)}"
                for item in recommendations
            )
        else:
            out.append(
                "No additional recommendations were recorded."
            )

        out.extend([
            "",
            "## Legal and Statutory References",
            "",
            (
                "Retrieved sources are provided for reference. "
                "Their retrieval does not establish applicability "
                "to every contract finding."
            ),
        ])

        if orchestration:
            for ref in orchestration.legal_references:
                page = (
                    f" | Page {ref.page_number}"
                    if ref.page_number is not None
                    else ""
                )

                out.append(
                    "- "
                    + _markdown_text(ref.source_title + page)
                )

                if ref.source_url:
                    out.append(
                        "  - "
                        + _markdown_text(ref.source_url)
                    )

        out.extend([
            "",
            "## Human Review and Governance",
            "",
            _review_status(checked),
            "",
            (
                "Overview source: "
                + _label(summary.overview_source)
            ),
        ])

        if checked.reviewer_note:
            out.extend([
                "",
                "**Reviewer note:** "
                + _markdown_text(checked.reviewer_note),
            ])

        out.extend(["", "## Analysis Limitations", ""])

        for warning in _unique_text(checked.warnings):
            out.append(f"- {_markdown_text(warning)}")

        if orchestration:
            out.extend([
                "",
                "## Technical Appendix",
                "",
                (
                    "- Analysis duration: "
                    f"{orchestration.duration_ms / 1000:.2f} seconds"
                ),
                f"- LLM calls: {orchestration.total_llm_calls}",
                f"- Total tokens: {orchestration.total_tokens}",
                (
                    "- Estimated model cost: "
                    f"USD {orchestration.estimated_cost_usd:.6f}"
                    if orchestration.estimated_cost_usd is not None
                    else "- Estimated model cost: Not available"
                ),
            ])

        out.extend([
            "",
            "## Disclaimer",
            "",
            _markdown_text(summary.disclaimer),
            "",
            DISCLAIMER,
        ])

        return "\n".join(out).strip() + "\n"

    # -----------------------------------------------------------------------
    # PDF export
    # -----------------------------------------------------------------------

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
        verified = _has_verified_findings(summary)

        verification = (
            orchestration.verification
            if orchestration else None
        )

        styles = _styles()
        buffer = BytesIO()

        doc = SimpleDocTemplate(
            buffer,
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=23 * mm,
            bottomMargin=22 * mm,
            title="LegalMind Contract Intelligence Report",
            author="LegalMind",
            subject="Evidence-based contract assessment",
            allowSplitting=True,
            pageCompression=1,
        )

        story = []
        width = doc.width
        section_number = 0

        # -------------------------------------------------------------------
        # Local rendering components
        # -------------------------------------------------------------------

        def heading(text):
            nonlocal section_number
            section_number += 1

            story.append(
                Paragraph(
                    f"{section_number:02d} / {_pdf_text(text)}",
                    styles["heading"],
                )
            )

        def subheading(text):
            story.append(
                Paragraph(
                    _pdf_text(text),
                    styles["subheading"],
                )
            )

        def body(text):
            if _plain(text):
                story.append(
                    Paragraph(
                        _pdf_text(text),
                        styles["body"],
                    )
                )

        def small(text):
            if _plain(text):
                story.append(
                    Paragraph(
                        _pdf_text(text),
                        styles["small"],
                    )
                )

        def bullet(text):
            if _plain(text):
                story.append(
                    Paragraph(
                        f"&bull; {_pdf_text(text)}",
                        styles["bullet"],
                    )
                )

        def notice(title, text, color=AMBER):
            story.append(
                Paragraph(
                    f'<font color="{color}">'
                    f"<b>{_pdf_text(title)}</b>"
                    "</font>",
                    styles["subheading"],
                )
            )
            body(text)

        def evidence_line(line: SummaryLine):
            content = [
                Paragraph(
                    f"&bull; {_pdf_text(line.text)}",
                    styles["bullet"],
                ),
                Paragraph(
                    _pdf_text(_evidence_text(line)),
                    styles["evidence"],
                ),
            ]

            story.append(KeepTogether(content))

        def evidence_lines(lines):
            for line in _unique_lines(lines):
                evidence_line(line)

        def table(headers, rows, fractions):
            story.append(
                _table(
                    headers,
                    rows,
                    [width * fraction for fraction in fractions],
                    styles,
                )
            )
            story.append(Spacer(1, 8))

        # -------------------------------------------------------------------
        # Report identity
        # -------------------------------------------------------------------

        story.append(
            Paragraph(
                "LEGAL INTELLIGENCE / CONFIDENTIAL",
                styles["eyebrow"],
            )
        )

        story.append(
            Paragraph(
                "Contract Analysis Report",
                styles["title"],
            )
        )

        story.append(
            Paragraph(
                _pdf_text(
                    document_name or "Contract document"
                ),
                styles["subtitle"],
            )
        )

        generated = datetime.now(timezone.utc).strftime(
            "%d %B %Y, %H:%M UTC"
        )

        table(
            ["Report identification", "Details"],
            [
                ("Report ID", checked.job_id),
                ("Generated", generated),
                ("Review status", _review_status(checked)),
                ("Analysis status", _label(summary.status)),
                (
                    "Overview source",
                    _label(summary.overview_source),
                ),
            ],
            [0.32, 0.68],
        )

        # -------------------------------------------------------------------
        # Executive assessment indicators
        # -------------------------------------------------------------------

        risk_value, risk_color = _risk_headline(summary)

        coverage_value = (
            f"{summary.risk.coverage:.0%}"
            if verified and summary.risk is not None
            else "Unavailable"
        )

        coverage_color = (
            GREEN
            if verified
            and summary.risk is not None
            and summary.risk.complete
            else AMBER
        )

        verification_result = summary.verification_result

        story.append(
            _metric_cards(
                [
                    (
                        "RISK CLASSIFICATION",
                        risk_value,
                        risk_color,
                    ),
                    (
                        "RISK RULE COVERAGE",
                        coverage_value,
                        coverage_color,
                    ),
                    (
                        "VERIFICATION",
                        _label(verification_result),
                        _status_color(verification_result),
                    ),
                ],
                width,
                styles,
            )
        )

        story.append(Spacer(1, 6))

        if not verified:
            notice(
                "Verification limitation",
                (
                    "The analysis did not pass verification. "
                    "Substantive findings are suppressed. "
                    "This report must not be relied upon as a "
                    "verified assessment of the contract."
                ),
                RED,
            )

        elif summary.risk is not None and not summary.risk.complete:
            notice(
                "Incomplete risk assessment",
                (
                    "The recorded risk score covers only the "
                    "assessed rules. Unassessed contractual "
                    "provisions may introduce additional risks."
                ),
            )

        # -------------------------------------------------------------------
        # 01 - Executive summary
        # -------------------------------------------------------------------

        heading("Executive Summary")

        subheading("Contract overview")
        body(_overview_text(summary))

        groups = (
            _group_facts(summary.key_facts)
            if verified
            else _group_facts([])
        )

        if verified:
            parties = groups["Contracting Parties"]
            terms = groups["Commercial and Legal Terms"]

            if parties:
                subheading("Identified contracting parties")
                evidence_lines(parties)

            if terms:
                subheading("Principal commercial and legal terms")
                evidence_lines(terms)

        subheading("Risk assessment conclusion")
        body(_risk_description(summary))

        subheading("Compliance assessment conclusion")
        body(_compliance_description(summary))

        subheading("Evidence and assessment limitations")

        if verification is not None:
            body(
                f"The verification process recorded "
                f"{verification.withheld_count} withheld "
                "finding(s). Withheld substantive content is "
                "not reproduced in this report."
            )

            if not verification.semantic_checked:
                body(
                    "Semantic verification was not performed. "
                    "Evidence validation should not be interpreted "
                    "as independent confirmation of legal meaning."
                )

        if summary.could_not_confirm:
            body(
                "Some contractual information requires further "
                "confirmation. The unresolved items are listed "
                "in the evidence verification section."
            )

        if not summary.could_not_confirm and verified:
            body(
                "No additional unresolved items were recorded "
                "in the released summary. This does not establish "
                "that every contract provision was assessed."
            )

        # -------------------------------------------------------------------
        # 02 - Key contract facts
        # -------------------------------------------------------------------

        heading("Key Contract Facts")

        body(
            "The following information is drawn from the released "
            "verification-filtered summary. Evidence references "
            "identify the supporting document passages."
        )

        if verified and summary.key_facts:
            for title, lines in groups.items():
                if lines:
                    subheading(title)
                    evidence_lines(lines)
        else:
            body("No verified contract facts are available.")

        # -------------------------------------------------------------------
        # 03 - Risk assessment
        # -------------------------------------------------------------------

        heading("Risk Assessment")

        body(_risk_description(summary))

        if verified and summary.risk is not None:
            risk = summary.risk

            table(
                ["Risk assessment measure", "Recorded result"],
                [
                    ("Recorded risk level", _label(risk.level)),
                    ("Risk points", risk.total_points),
                    ("Rule coverage", f"{risk.coverage:.0%}"),
                    (
                        "Assessment completeness",
                        "Complete" if risk.complete else "Incomplete",
                    ),
                ],
                [0.58, 0.42],
            )

            body(risk.note)

            subheading("Recorded risk findings")

            if risk.lines:
                evidence_lines([
                    line.model_copy(update={"text": reader_risk_line(line.text)})
                    for line in risk.lines
                ])
            else:
                body(
                    "No triggered risk findings are present "
                    "in the released summary. This does not "
                    "establish that the contract is risk-free."
                )

            rule_outcomes = getattr(risk, "rule_outcomes", None) or []
            if rule_outcomes:
                subheading("What we checked in your contract")
                evidence_lines([
                    SummaryLine(
                        text=(
                            f"{risk_title(item.rule_name)}: {risk_outcome(item.outcome)}. "
                            f"{risk_reason(item.reason)} ({item.points} risk points)."
                        ),
                        citations=list(item.citations),
                    )
                    for item in rule_outcomes
                ])

        if verified and summary.suggestions:
            subheading("Additional potential risks")

            body(
                "These advisory observations require further "
                "investigation. They are not confirmed risk "
                "findings and are not included in the recorded "
                "rule-based risk score."
            )

            evidence_lines(summary.suggestions)

        # -------------------------------------------------------------------
        # 04 - Compliance assessment
        # -------------------------------------------------------------------

        heading("Compliance Checks")

        body(_compliance_description(summary))

        if verified and summary.compliance:
            compliance_lines = _unique_lines(
                summary.compliance
            )

            unmet = [
                line for line in compliance_lines
                if line.text.startswith("Not met:")
            ]

            met = [
                line for line in compliance_lines
                if line.text.startswith("Met:")
            ]

            other = [
                line for line in compliance_lines
                if not line.text.startswith(
                    ("Met:", "Not met:")
                )
            ]

            table(
                ["Released compliance outcome", "Count"],
                [
                    ("Policy checks met", len(met)),
                    ("Policy checks not met", len(unmet)),
                    ("Other released observations", len(other)),
                ],
                [0.76, 0.24],
            )

            if unmet:
                subheading("Policy exceptions and corrective actions")
                evidence_lines(unmet)

            if met:
                subheading("Policy requirements recorded as met")
                evidence_lines(met)

            if other:
                subheading("Additional compliance observations")
                evidence_lines(other)

        body(
            "The absence of a non-compliant finding must not "
            "be interpreted as proof of legal compliance. "
            "Unresolved and unassessed requirements may require "
            "targeted document review."
        )

        # -------------------------------------------------------------------
        # 05 - Verification
        # -------------------------------------------------------------------

        heading("Evidence Verification")

        if verification is not None:
            rows = [
                (
                    "Verification result",
                    _label(verification.result),
                ),
                (
                    "Semantic verification",
                    "Performed"
                    if verification.semantic_checked
                    else "Not performed",
                ),
                (
                    "Withheld findings",
                    verification.withheld_count,
                ),
            ]

            rows.extend(
                (_label(key), value)
                for key, value in sorted(
                    verification.counts.items()
                )
            )

            table(
                ["Verification measure", "Result"],
                rows,
                [0.66, 0.34],
            )

            if verification.issue_codes:
                subheading("Recorded verification issue categories")

                for code in _unique_text(
                    verification.issue_codes
                ):
                    bullet(_label(code))

        else:
            body(
                "Detailed verification metadata is unavailable "
                "for this analysis."
            )

        subheading("Items requiring further confirmation")

        gaps = _unique_text([reader_risk_gap(item) for item in summary.could_not_confirm])

        if gaps:
            for item in gaps:
                bullet(item)
        else:
            body(
                "No additional unresolved items were recorded "
                "in the released summary."
            )

        # -------------------------------------------------------------------
        # 06 - Recommendations
        # -------------------------------------------------------------------

        heading("Recommendations and Next Actions")

        recommendations = _recommendations(checked)

        if recommendations:
            body(
                "The following actions were recorded by the "
                "released analysis and review workflow."
            )

            for index, recommendation in enumerate(
                recommendations,
                start=1,
            ):
                story.append(
                    Paragraph(
                        f"<b>{index:02d}.</b> "
                        f"{_pdf_text(recommendation)}",
                        styles["body"],
                    )
                )
        else:
            body(
                "No additional recommendations were recorded."
            )

        # -------------------------------------------------------------------
        # 07 - Legal research
        # -------------------------------------------------------------------

        heading("Legal and Statutory References")

        references = (
            orchestration.legal_references
            if orchestration else []
        )

        if references:
            body(
                "The following sources were retrieved during "
                "legal research. These references are not "
                "independent legal opinions and do not establish "
                "the applicability of a statute to every finding."
            )

            grouped_references = {}

            for ref in references:
                key = (
                    _plain(ref.source_title),
                    _plain(ref.source_url),
                )

                pages = grouped_references.setdefault(
                    key,
                    set(),
                )

                if ref.page_number is not None:
                    pages.add(ref.page_number)

            for (title, url), pages in grouped_references.items():
                subheading(title or "Reference source")

                if pages:
                    body(
                        "Retrieved source pages: "
                        + ", ".join(
                            str(page)
                            for page in sorted(pages)
                        )
                    )

                if url:
                    small(url)

        else:
            body(
                "No statutory reference sources were recorded."
            )

        # -------------------------------------------------------------------
        # 08 - Governance
        # -------------------------------------------------------------------

        heading("Human Review and Governance")

        body(_review_status(checked))

        if checked.reviewed:
            body(
                "The result has passed the configured "
                "human-review release process. This does not "
                "constitute a legal certification or guarantee "
                "that every contractual issue has been resolved."
            )

        if checked.reviewer_note:
            subheading("Reviewer comments")
            body(checked.reviewer_note)

        small(
            "Executive overview source: "
            + _label(summary.overview_source)
        )

        # -------------------------------------------------------------------
        # 09 - Limitations
        # -------------------------------------------------------------------

        heading("Assessment Scope and Limitations")

        for warning in _unique_text(checked.warnings):
            bullet(warning)

        body(summary.disclaimer)
        body(DISCLAIMER)

        # -------------------------------------------------------------------
        # Technical appendix
        # -------------------------------------------------------------------

        if orchestration is not None:
            story.append(PageBreak())

            story.append(
                Paragraph(
                    "APPENDIX A / TECHNICAL RECORD",
                    styles["eyebrow"],
                )
            )

            story.append(
                Paragraph(
                    "Analysis Execution Record",
                    styles["title"],
                )
            )

            body(
                "Operational metadata is provided for auditability "
                "and performance monitoring. These measurements "
                "do not determine legal accuracy."
            )

            estimated_cost = (
                f"USD {orchestration.estimated_cost_usd:.6f}"
                if orchestration.estimated_cost_usd is not None
                else "Not available"
            )

            table(
                ["Execution measure", "Recorded value"],
                [
                    (
                        "Analysis duration",
                        f"{orchestration.duration_ms / 1000:.2f} seconds",
                    ),
                    (
                        "Total model calls",
                        orchestration.total_llm_calls,
                    ),
                    (
                        "Total tokens",
                        orchestration.total_tokens,
                    ),
                    (
                        "Estimated model cost",
                        estimated_cost,
                    ),
                    (
                        "Guardrail blocks",
                        orchestration.guardrail_blocks,
                    ),
                    (
                        "Guardrail flags",
                        orchestration.guardrail_flags,
                    ),
                    (
                        "Human review required",
                        "Yes"
                        if orchestration.needs_human_review
                        else "No",
                    ),
                ],
                [0.60, 0.40],
            )

            if orchestration.steps:
                subheading("Agent execution records")

                table(
                    [
                        "Agent",
                        "Status",
                        "Seconds",
                        "Calls",
                        "Tokens",
                    ],
                    [
                        (
                            _label(step.agent),
                            _label(step.status),
                            f"{step.duration_ms / 1000:.2f}",
                            step.llm_calls,
                            step.tokens,
                        )
                        for step in orchestration.steps
                    ],
                    [0.34, 0.18, 0.17, 0.13, 0.18],
                )

                small(
                    "Agent durations may overlap because workflow "
                    "stages can execute concurrently."
                )

            if orchestration.review_codes:
                subheading("Review trigger categories")

                for code in _unique_text(
                    orchestration.review_codes
                ):
                    bullet(_label(code))

            small(
                "Model cost is an estimate and may differ "
                "from actual provider billing."
            )

        doc.build(
            story,
            onFirstPage=_page_frame,
            onLaterPages=_page_frame,
        )

        return buffer.getvalue()
