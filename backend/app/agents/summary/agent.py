import logging
import re

from app.agents.base_agent import BaseAgent
from app.agents.contract.schemas import ContractAnalysis, EvidenceRef
from app.agents.summary.prompts import build_messages
from app.agents.summary.schemas import (
    OverviewDraft,
    RiskSummary,
    SummaryInput,
    SummaryLine,
    SummaryReport,
)
from app.utils.text_utils import numbers_in  # belongs in utils; moved when a third user appears
from app.agents.verification.schemas import VerificationReport
from app.business_logic.scoring_engine import score_risks
from app.knowledge.citation_manager import extract_citations
from app.schemas.document import BuiltContext

logger = logging.getLogger(__name__)

DISCLAIMER = (
    "This is an automated analysis of the uploaded document, not legal advice. "
    "Findings depend on the text that was retrieved and should be reviewed by a qualified person."
)
UNVERIFIED_OVERVIEW = (
    "This analysis could not be verified, so no findings are shown. "
    "Review the reasons below or have the document reviewed manually."
)
FACT_LABELS = {
    "effective_date": "Effective date",
    "term_or_expiry": "Term or expiry",
    "termination_notice": "Termination notice",
    "breach_cure_period": "Breach cure period",
    "non_renewal_notice": "Non-renewal notice",
    "payment_terms": "Payment terms",
    "governing_law": "Governing law",
}
MAX_OUTPUT_TOKENS = 1500
MAX_FEED_LINES = 25
# Already covered by the lines and the risk note, so not repeated as gaps
REDUNDANT_ISSUES = {"compliance_unresolved", "risk_coverage_incomplete"}

_CITE = re.compile(r"\[E\d+\]")
# Stopgap until the output guardrail exists (Phase 8)
_BANNED = re.compile(
    r"\b(illegal|unlawful|unenforceable|enforceable|void|voidable|invalid|"
    r"you should (?:sign|not sign)|do not sign)\b",
    re.I,
)


def _cite(refs: list[EvidenceRef], pages: dict[str, int]) -> list[str]:
    out: list[str] = []
    for r in refs:
        s = r.label + (f" p.{pages[r.label]}" if r.label in pages else "")
        if s not in out:
            out.append(s)
    return out


def _line(text: str, refs: list[EvidenceRef], pages: dict[str, int]) -> SummaryLine:
    return SummaryLine(text=text, citations=_cite(refs, pages))


def _feed(line: SummaryLine) -> str:
    return line.text + " " + "".join(f"[{c.split()[0]}]" for c in line.citations)


def _describe(item_id: str, analysis: ContractAnalysis) -> str:
    """Name a withheld item WITHOUT showing its unverified value."""
    kind, _, key = item_id.partition(":")
    if kind == "fact":
        return key.replace("_", " ")
    if kind == "party":
        return "a party entry"
    if kind == "clause":
        try:
            return f"a {analysis.clauses[int(key)].clause_type.replace('_', ' ')} clause entry"
        except (ValueError, IndexError):
            return "a clause entry"
    if kind == "obligation":
        return "an obligation entry"
    return "a suggested risk"


def _item_gaps(v: VerificationReport, analysis: ContractAnalysis) -> list[str]:
    bad = [i for i in v.items if i.verdict != "verified"]
    if not bad:
        return []
    parts = [f"{_describe(i.item_id, analysis)} ({i.verdict.replace('_', ' ')})" for i in bad]
    return ["Withheld because they could not be verified: " + "; ".join(parts)]


def _key_facts(a: ContractAnalysis, verified: set[str], pages: dict[str, int]) -> list[SummaryLine]:
    lines: list[SummaryLine] = []
    for field, label in FACT_LABELS.items():
        fact = getattr(a, field)
        if fact is not None and f"fact:{field}" in verified:
            lines.append(_line(f"{label}: {fact.value}", fact.evidence, pages))
    for i, p in enumerate(a.parties):
        if f"party:{i}" in verified:
            role = f" ({p.role})" if p.role else ""
            lines.append(_line(f"Party: {p.name}{role}", p.evidence, pages))
    for i, c in enumerate(a.clauses):
        if f"clause:{i}" in verified:
            lines.append(_line(f"{c.clause_type.replace('_', ' ').title()} clause: {c.summary}", c.evidence, pages))
    for i, o in enumerate(a.obligations):
        if f"obligation:{i}" in verified:
            deadline = f" (deadline: {o.deadline})" if o.deadline else ""
            lines.append(_line(f"Obligation of {o.obligated_party}: {o.action}{deadline}", o.evidence, pages))
    return lines


def _compliance(report, withheld: set[str], pages: dict[str, int]):
    if report is None:
        return [], []

    lines: list[SummaryLine] = []
    gaps: list[str] = []

    not_found = 0
    needs_review = 0
    withheld_count = 0

    for finding in report.findings:
        if f"compliance:{finding.rule_id}" in withheld:
            withheld_count += 1
            continue

        if finding.status in ("compliant", "non_compliant"):
            status = "Met" if finding.status == "compliant" else "Not met"

            text = f"{status}: {finding.rule_name}. {finding.detail}."

            if finding.status == "non_compliant" and finding.suggested_action:
                text += f" Suggested action: {finding.suggested_action}"

            lines.append(_line(text, finding.evidence, pages))

        elif finding.status == "not_found":
            not_found += 1

        else:
            needs_review += 1

    if not_found:
        gaps.append(
            f"{not_found} compliance check(s) could not be confirmed "
            "from the retrieved text. This does not mean the contract "
            "fails those checks; a targeted search or manual review is needed."
        )

    if needs_review:
        gaps.append(
            f"{needs_review} compliance check(s) require human review."
        )

    if withheld_count:
        gaps.append(
            f"{withheld_count} compliance finding(s) were withheld "
            "because the supporting information could not be verified."
        )

    return lines, gaps


def _risk(report, withheld: set[str], pages: dict[str, int]):
    if report is None:
        return None, []

    adjusted = [
        finding.model_copy(update={"outcome": "unassessed", "points": 0})
        if f"risk:{finding.rule_id}" in withheld
        else finding
        for finding in report.findings
    ]

    score = score_risks(adjusted)

    lines: list[SummaryLine] = []
    unassessed_count = 0
    review_count = 0

    for finding in adjusted:
        if finding.outcome == "triggered":
            text = (
                f"{finding.severity.upper()} risk: {finding.rule_name}. "
                f"{finding.detail}."
            )

            if finding.suggested_action:
                text += f" Suggested action: {finding.suggested_action}"

            lines.append(_line(text, finding.evidence, pages))

        elif finding.outcome == "unassessed":
            unassessed_count += 1

        elif finding.outcome == "needs_review":
            review_count += 1

    if score.level == "not_assessed":
        note = (
            "A reliable overall risk level could not be determined "
            "because none of the configured risk checks could be assessed."
        )
    elif score.complete:
        note = (
            f"All {score.rules_total} configured risk checks were assessed "
            "using verified contract information."
        )
    else:
        note = (
            f"{score.coverage:.0%} of the {score.rules_total} configured "
            "risk checks were assessed using verified contract information. "
            "The actual risk may be higher because some checks could not be completed."
        )

    gaps: list[str] = []

    if unassessed_count:
        gaps.append(
            f"{unassessed_count} risk check(s) could not be assessed "
            "because the required information was unavailable or unverified."
        )

    if review_count:
        gaps.append(
            f"{review_count} risk check(s) require human review."
        )

    summary = RiskSummary(
        level=score.level,
        total_points=score.total_points,
        coverage=score.coverage,
        complete=score.complete,
        note=note,
        lines=lines,
    )

    return summary, gaps

def _overview_ok(text: str, feed_text: str, used: set[str], context: BuiltContext) -> bool:
    ctx = BuiltContext(text="", evidence=[e for e in context.evidence if e.label in used], truncated=False)
    report = extract_citations(text, ctx)
    if not report.has_citations or report.invalid_labels or _BANNED.search(text):
        return False
    return numbers_in(_CITE.sub("", text)) <= numbers_in(_CITE.sub("", feed_text))


def _template_overview(
    v: VerificationReport,
    n_verified: int,
    risk: RiskSummary | None,
    key_facts: list[SummaryLine] | None = None,
) -> str:
    """Build a short overview from verified contract provisions only."""

    key_facts = key_facts or []

    clauses = [
        item.text.split(" clause:", 1)[0].strip().lower()
        for item in key_facts
        if " clause:" in item.text
    ]

    clauses = list(dict.fromkeys(clauses))

    if clauses:
        if len(clauses) == 1:
            coverage = f"a provision concerning {clauses[0]}"
        elif len(clauses) == 2:
            coverage = f"provisions concerning {clauses[0]} and {clauses[1]}"
        else:
            coverage = (
                "provisions concerning "
                + ", ".join(clauses[:-1])
                + f" and {clauses[-1]}"
            )

        return (
            "The verified information identifies an agreement containing "
            f"{coverage}. The specific contractual terms and responsibilities "
            "are outlined in the key points below."
        )

    if key_facts:
        return (
            "The document contains verified contractual information. "
            "The available details are presented in the key points below."
        )

    return (
        "A detailed summary could not be established from the verified "
        "information available. Please review the items requiring confirmation."
    )

def _deduplicate_lines(lines: list[SummaryLine]) -> list[SummaryLine]:
    """Remove exact duplicate text while preserving all evidence citations."""
    unique: dict[str, SummaryLine] = {}

    for line in lines:
        key = " ".join(line.text.split()).casefold()

        if key not in unique:
            unique[key] = line
            continue

        existing = unique[key]
        citations = list(dict.fromkeys(
            existing.citations + line.citations
        ))

        unique[key] = existing.model_copy(
            update={"citations": citations}
        )

    return list(unique.values())

def _overview_for_report(report: SummaryReport) -> str:
    """Replace internal evidence labels with page references in the overview."""
    page_by_label: dict[str, int] = {}

    lines = list(report.key_facts) + list(report.compliance) + list(report.suggestions)
    if report.risk is not None:
        lines.extend(report.risk.lines)

    for line in lines:
        for citation in line.citations:
            match = re.fullmatch(r"(E\d+)\s+p\.(\d+)", citation.strip())
            if match:
                page_by_label.setdefault(match.group(1), int(match.group(2)))

    def replace_citation(match: re.Match[str]) -> str:
        label = match.group(1)
        page = page_by_label.get(label)
        return f"(Page {page})" if page is not None else ""

    overview = re.sub(r"\[(E\d+)\]", replace_citation, report.overview)
    overview = re.sub(r"[ \t]{2,}", " ", overview)
    overview = re.sub(r"\s+([,.;])", r"\1", overview)
    return overview.strip()

def _reader_facing_gap(item: str) -> str | None:
    """Convert internal workflow diagnostics into safe, useful report language."""
    text = item.casefold()

    if "recommendations could not be generated" in text:
        return "Recommendations could not be generated for this document."

    if "withheld as suspicious" in text:
        return (
            "Some document or reference passages were excluded because they "
            "were flagged as suspicious. The analysis does not rely on those passages."
        )

    if "step failed" in text and "results are missing" in text:
        return (
            "Some analysis results could not be completed and are not included "
            "in this report."
        )

    if "automated safety check" in text or "output guardrail" in text:
        return (
            "Some automated checks required parts of the analysis to be "
            "corrected or excluded."
        )

    return item

def render_markdown(r: SummaryReport) -> str:
    def fmt(line: SummaryLine) -> str:
        page_numbers = []

        for citation in line.citations:
            match = re.search(r"\bp\.(\d+)", citation)
            if match:
                page = int(match.group(1))
                if page not in page_numbers:
                    page_numbers.append(page)

        suffix = ""
        if page_numbers:
            pages = ", ".join(str(page) for page in page_numbers)
            suffix = f" (Page {pages})"

        return f"- {line.text}{suffix}"

    out = [
        "## Document summary",
        _overview_for_report(r),
        "",
    ]

    if r.key_facts:
        facts = _deduplicate_lines(r.key_facts)

        parties = [
            x for x in facts if x.text.startswith("Party:")
        ]

        commercial = [
            x for x in facts
            if x.text.startswith((
                "Effective date:",
                "Term or expiry:",
                "Termination notice:",
                "Breach cure period:",
                "Non-renewal notice:",
                "Payment terms:",
                "Governing law:",
            ))
        ]

        clauses = [
            x for x in facts
            if " clause:" in x.text
        ]

        obligations = [
            x for x in facts
            if x.text.startswith("Obligation of ")
        ]

        categorized = parties + commercial + clauses + obligations
        other = [x for x in facts if x not in categorized]

        out += ["## Key points", ""]

        groups = [
            ("Parties", parties),
            ("Commercial and legal terms", commercial),
            ("Important contract provisions", clauses),
            ("Responsibilities and obligations", obligations),
            ("Other verified details", other),
        ]

        for heading, items in groups:
            if items:
                out += [
                    f"### {heading}",
                    *[fmt(x) for x in items],
                    "",
                ]

    if r.compliance:
        out += [
            "## Compliance findings",
            *[fmt(x) for x in _deduplicate_lines(r.compliance)],
            "",
        ]

    if r.risk is not None:
        out += [
            "## Risk assessment",
            f"**Overall level:** {r.risk.level.replace('_', ' ').title()}",
            r.risk.note,
        ]

        if r.risk.lines:
            out += [
                *[fmt(x) for x in _deduplicate_lines(r.risk.lines)]
            ]

        out.append("")

    if r.suggestions or r.could_not_confirm:
        out += [
            "## Items requiring review",
            "",
        ]

        if r.suggestions:
            out += [
                "### Potential issues to investigate",
                "_These are unverified suggestions, not confirmed contract risks._",
                *[fmt(x) for x in _deduplicate_lines(r.suggestions)],
                "",
            ]

        if r.could_not_confirm:
            reader_gaps = [
                _reader_facing_gap(item)
                for item in r.could_not_confirm
            ]
            reader_gaps = list(dict.fromkeys(
                item for item in reader_gaps if item
            ))

            if reader_gaps:
                out += [
                    "### Information requiring confirmation",
                    *[f"- {item}" for item in reader_gaps],
                    "",
                ]

    out += [
        "## Disclaimer",
        r.disclaimer,
    ]

    return "\n".join(out)

class SummaryAgent(BaseAgent[SummaryInput, SummaryReport]):
    name = "summary"
    description = "Builds the user-facing report from verified findings only"
    input_schema = SummaryInput
    output_schema = SummaryReport

    async def execute(self, data: SummaryInput) -> SummaryReport:
        v = data.verification
        pages = {e.label: e.page_number for e in data.context.evidence}

        if v.result == "fail":
            report = SummaryReport(
                document_id=data.document_id, status="unverified", verification_result=v.result,
                overview=UNVERIFIED_OVERVIEW, overview_source="template",
                key_facts=[], compliance=[], risk=None, suggestions=[],
                could_not_confirm=[i.detail for i in v.issues] + _item_gaps(v, data.analysis),
                disclaimer=DISCLAIMER, markdown="",
            )
            return report.model_copy(update={"markdown": render_markdown(report)})

        verified = {i.item_id for i in v.items if i.verdict == "verified"}
        withheld = set(v.withheld_finding_ids)

        key_facts = _key_facts(data.analysis, verified, pages)
        comp_lines, comp_gaps = _compliance(data.compliance, withheld, pages)
        risk, risk_gaps = _risk(data.risk, withheld, pages)
        suggestions = [
            _line(f"{c.title}: {c.description}", c.evidence, pages)
            for i, c in enumerate(data.risk.candidates if data.risk else [])
            if f"candidate:{i}" in verified
        ]
        issue_gaps = [i.detail for i in v.issues if i.code not in REDUNDANT_ISSUES]
        gaps = _item_gaps(v, data.analysis) + comp_gaps + risk_gaps + issue_gaps

        overview, source = (
            _template_overview(v, len(verified), risk, key_facts),
            "template",
        )
        cited = (key_facts + comp_lines + (risk.lines if risk else []))[:MAX_FEED_LINES]
        used = {c.split()[0] for line in cited for c in line.citations}

        if data.include_overview and used:
            feed = [_feed(line) for line in cited]
            if risk is not None:
                lower = " (a lower bound)" if risk.level != "not_assessed" and not risk.complete else ""
                feed.append(f"Risk level from verified items: {risk.level.replace('_', ' ')}{lower}")
            try:
                draft = await self.ask_structured(
                    build_messages(feed), OverviewDraft, max_tokens=MAX_OUTPUT_TOKENS
                )
                text = draft.overview.strip()
                if _overview_ok(text, "\n".join(feed), used, data.context):
                    overview, source = text, "model"
                else:
                    logger.warning("Summary overview rejected by code checks; using template")
            except Exception as exc:  # the report is still complete without the overview
                logger.error("Summary overview failed: %s", type(exc).__name__)

        report = SummaryReport(
            document_id=data.document_id,
            status="ok" if not gaps else "ok_with_gaps",
            verification_result=v.result,
            overview=overview, overview_source=source,
            key_facts=key_facts, compliance=comp_lines, risk=risk,
            suggestions=suggestions, could_not_confirm=gaps,
            disclaimer=DISCLAIMER, markdown="",
        )
        return report.model_copy(update={"markdown": render_markdown(report)})