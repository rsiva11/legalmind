"""Evidence-based executive contract summaries and report rendering."""

from __future__ import annotations

import logging
import re
from collections import defaultdict

from app.agents.base_agent import BaseAgent
from app.agents.contract.schemas import (
    ContractAnalysis,
    EvidenceRef,
)
from app.agents.summary.schemas import (
    RiskSummary,
    RiskRuleSummary,
    SummaryInput,
    SummaryLine,
    SummaryReport,
)
from app.agents.verification.projection import (
    project_verified_analysis,
)
from app.business_logic.scoring_engine import score_risks
from app.agents.summary.risk_presentation import (
    risk_title, risk_outcome, risk_reason, risk_gap, reader_risk_gap,
)


logger = logging.getLogger(__name__)


DISCLAIMER = (
    "This automated assessment is limited to the retrieved "
    "contract evidence and configured assessment rules. "
    "It is not a legal opinion, certification of compliance "
    "or guarantee of enforceability. Material contractual "
    "decisions require qualified legal review."
)

UNVERIFIED_OVERVIEW = (
    "A reliable contract assessment could not be established "
    "from the available verified evidence. Substantive findings "
    "are withheld. Review the original contract and resolve "
    "the outstanding verification issues."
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

FACT_PRIORITY = (
    "payment_terms",
    "term_or_expiry",
    "effective_date",
    "termination_notice",
    "breach_cure_period",
    "non_renewal_notice",
    "governing_law",
)

CLAUSE_PRIORITY = {
    "liability": 0,
    "indemnity": 1,
    "termination": 2,
    "payment": 3,
    "renewal": 4,
    "confidentiality": 5,
    "data_protection": 6,
    "intellectual_property": 7,
    "warranties": 8,
    "dispute_resolution": 9,
    "governing_law": 10,
    "force_majeure": 11,
    "notices": 12,
}

REDUNDANT_ISSUES = {
    "compliance_unresolved",
    "risk_coverage_incomplete",
}

MAX_OVERVIEW_FACTS = 5
MAX_OVERVIEW_CLAUSES = 3
MAX_OVERVIEW_OBLIGATIONS = 3
MAX_OVERVIEW_RISKS = 3
MAX_OVERVIEW_EXCEPTIONS = 3


def _clean(text: str) -> str:
    """Normalize whitespace without rewriting contractual meaning."""

    return " ".join(text.split())


def _unique_strings(values: list[str]) -> list[str]:
    unique: dict[str, str] = {}

    for value in values:
        text = _clean(value)

        if text:
            unique.setdefault(
                text.casefold(),
                text,
            )

    return list(unique.values())


def _cite(
    refs: list[EvidenceRef],
    pages: dict[str, int],
) -> list[str]:
    citations = []

    for reference in refs:
        label = reference.label

        citation = (
            f"{label} p.{pages[label]}"
            if label in pages
            else label
        )

        if citation not in citations:
            citations.append(citation)

    return citations


def _line(
    text: str,
    refs: list[EvidenceRef],
    pages: dict[str, int],
) -> SummaryLine:
    return SummaryLine(
        text=_clean(text),
        citations=_cite(refs, pages),
    )


def _deduplicate_lines(
    lines: list[SummaryLine],
) -> list[SummaryLine]:
    unique: dict[str, SummaryLine] = {}

    for line in lines:
        text = _clean(line.text)

        if not text:
            continue

        key = text.casefold()

        if key not in unique:
            unique[key] = SummaryLine(
                text=text,
                citations=list(
                    dict.fromkeys(line.citations)
                ),
            )
            continue

        existing = unique[key]

        unique[key] = SummaryLine(
            text=existing.text,
            citations=list(dict.fromkeys(
                existing.citations + line.citations
            )),
        )

    return list(unique.values())


def _inline(line: SummaryLine) -> str:
    """Render a complete finding with its original evidence labels."""

    labels = list(dict.fromkeys(
        citation.split()[0]
        for citation in line.citations
        if citation.strip()
    ))

    suffix = " ".join(
        f"[{label}]"
        for label in labels
    )

    if suffix:
        return f"{line.text} {suffix}"

    return line.text


def _describe(
    item_id: str,
    analysis: ContractAnalysis,
) -> str:
    """Describe a withheld item without reproducing its value."""

    kind, _, key = item_id.partition(":")

    if kind == "fact":
        return FACT_LABELS.get(
            key,
            "a contractual fact",
        )

    if kind == "party":
        return "a contracting party entry"

    if kind == "clause":
        try:
            index = int(key)

            if index >= 0:
                clause = analysis.clauses[index]

                return (
                    clause.clause_type
                    .replace("_", " ")
                    + " clause entry"
                )

        except (ValueError, IndexError):
            pass

        return "a contractual clause entry"

    if kind == "obligation":
        return "a contractual obligation entry"

    return "a potential risk observation"


def _item_gaps(
    data: SummaryInput,
    excluded_ids: set[str],
) -> list[str]:
    verification = data.verification

    excluded = (
        excluded_ids
        | set(verification.withheld_item_ids)
        | {
            item.item_id
            for item in verification.items
            if item.verdict != "verified"
        }
    )

    if not excluded:
        return []

    grouped: dict[str, int] = defaultdict(int)

    for item_id in sorted(excluded):
        description = _describe(
            item_id,
            data.analysis,
        )

        grouped[description] += 1

    return [
        (
            f"{count} {description} item(s) could not "
            "be confirmed and were excluded from "
            "substantive findings."
        )
        for description, count in grouped.items()
    ]


def _extraction_gaps(
    data: SummaryInput,
) -> list[str]:
    analysis = data.analysis
    gaps: list[str] = []

    if (
        analysis.context_truncated
        or data.context.truncated
    ):
        gaps.append(
            "Retrieved contract evidence was truncated. "
            "Review omitted passages before relying on "
            "the assessment."
        )

    if not analysis.evidence_labels:
        gaps.append(
            "Contract extraction contains no recorded "
            "evidence labels."
        )

    if analysis.dropped_unverified:
        gaps.append(
            f"{analysis.dropped_unverified} extracted "
            "item(s) were excluded because supporting "
            "evidence could not be established."
        )

    completeness = getattr(
        analysis,
        "completeness",
        None,
    )

    if completeness is None:
        gaps.append(
            "Extraction-stage completeness was not recorded. "
            "The analysis cannot establish that every "
            "material contractual provision was examined."
        )

    else:
        status = getattr(
            completeness,
            "status",
            "unknown",
        )

        if status != "complete":
            gaps.append(
                "Contract extraction is incomplete or its "
                "coverage is uncertain. Review missing "
                "contractual information against the "
                "original document."
            )

    return gaps


def _key_facts(
    analysis: ContractAnalysis,
    verified: set[str],
    pages: dict[str, int],
) -> list[SummaryLine]:
    lines: list[SummaryLine] = []

    # Identify parties before presenting their terms.
    for index, party in enumerate(analysis.parties):
        if f"party:{index}" not in verified:
            continue

        role = (
            f" ({party.role})"
            if party.role
            else ""
        )

        lines.append(_line(
            f"Party: {party.name}{role}",
            party.evidence,
            pages,
        ))

    # Prioritize principal commercial facts.
    for field in FACT_PRIORITY:
        fact = getattr(analysis, field)

        if (
            fact is not None
            and f"fact:{field}" in verified
        ):
            lines.append(_line(
                f"{FACT_LABELS[field]}: {fact.value}",
                fact.evidence,
                pages,
            ))

    # Keep original indexes for verification identity.
    clauses = sorted(
        enumerate(analysis.clauses),
        key=lambda entry: (
            CLAUSE_PRIORITY.get(
                entry[1].clause_type,
                100,
            ),
            entry[0],
        ),
    )

    for index, clause in clauses:
        if f"clause:{index}" not in verified:
            continue

        name = (
            clause.clause_type
            .replace("_", " ")
            .title()
        )

        lines.append(_line(
            f"{name} clause: {clause.summary}",
            clause.evidence,
            pages,
        ))

    # Group obligations by their recorded responsible party.
    # Do not infer equivalence between different party names.
    obligations = sorted(
        enumerate(analysis.obligations),
        key=lambda entry: (
            _clean(
                entry[1].obligated_party
            ).casefold(),
            entry[0],
        ),
    )

    for index, obligation in obligations:
        if f"obligation:{index}" not in verified:
            continue

        deadline = (
            f" (deadline: {obligation.deadline})"
            if obligation.deadline
            else ""
        )

        lines.append(_line(
            (
                f"Obligation of {obligation.obligated_party}: "
                f"{obligation.action}{deadline}"
            ),
            obligation.evidence,
            pages,
        ))

    return _deduplicate_lines(lines)


def _verified_refs(
    analysis: ContractAnalysis,
    verified: set[str],
) -> set[tuple[str, str]]:
    """Collect exact evidence references of retained findings."""

    references: set[tuple[str, str]] = set()

    def add(refs: list[EvidenceRef]) -> None:
        references.update(
            (reference.label, reference.quote)
            for reference in refs
        )

    for field in FACT_LABELS:
        fact = getattr(analysis, field)

        if (
            fact is not None
            and f"fact:{field}" in verified
        ):
            add(fact.evidence)

    collections = (
        ("party", analysis.parties),
        ("clause", analysis.clauses),
        ("obligation", analysis.obligations),
    )

    for kind, items in collections:
        for index, item in enumerate(items):
            if f"{kind}:{index}" in verified:
                add(item.evidence)

    return references


def _unverified_refs(
    analysis: ContractAnalysis,
    verified: set[str],
) -> set[tuple[str, str]]:
    """Identify references also used by excluded contract items."""

    excluded: set[tuple[str, str]] = set()

    def add(refs: list[EvidenceRef]) -> None:
        excluded.update(
            (reference.label, reference.quote)
            for reference in refs
        )

    for field in FACT_LABELS:
        fact = getattr(analysis, field)

        if (
            fact is not None
            and f"fact:{field}" not in verified
        ):
            add(fact.evidence)

    collections = (
        ("party", analysis.parties),
        ("clause", analysis.clauses),
        ("obligation", analysis.obligations),
    )

    for kind, items in collections:
        for index, item in enumerate(items):
            if f"{kind}:{index}" not in verified:
                add(item.evidence)

    return excluded


def _supported(
    evidence: list[EvidenceRef],
    safe_refs: set[tuple[str, str]],
) -> bool:
    return bool(evidence) and all(
        (reference.label, reference.quote) in safe_refs
        for reference in evidence
    )


def _compliance(
    report,
    withheld: set[str],
    safe_refs: set[tuple[str, str]],
    pages: dict[str, int],
) -> tuple[list[SummaryLine], list[str]]:
    if report is None:
        return [], [
            "Compliance assessment results are unavailable."
        ]

    lines: list[SummaryLine] = []

    counts = {
        "not_found": 0,
        "needs_review": 0,
        "withheld": 0,
    }

    for finding in report.findings:
        finding_id = (
            f"compliance:{finding.rule_id}"
        )

        if finding_id in withheld:
            counts["withheld"] += 1
            continue

        if finding.status in {
            "not_found",
            "needs_review",
        }:
            counts[finding.status] += 1
            continue

        if not _supported(
            finding.evidence,
            safe_refs,
        ):
            counts["withheld"] += 1
            continue

        if finding.status == "compliant":
            prefix = "Met"

        elif finding.status == "non_compliant":
            prefix = "Not met"

        else:
            counts["needs_review"] += 1
            continue

        text = (
            f"{prefix}: {finding.rule_name}. "
            f"{finding.detail}"
        )

        # Do not reproduce unverified model explanations.
        if finding.status == "non_compliant":
            text += (
                " Review the identified policy exception "
                "against the contract and applicable "
                "organizational requirements."
            )

        lines.append(_line(
            text,
            finding.evidence,
            pages,
        ))

    gaps: list[str] = []

    if counts["not_found"]:
        gaps.append(
            f"{counts['not_found']} compliance check(s) "
            "could not be confirmed. Absence of retrieved "
            "evidence does not prove non-compliance."
        )

    if counts["needs_review"]:
        gaps.append(
            f"{counts['needs_review']} compliance check(s) "
            "require human assessment."
        )

    if counts["withheld"]:
        gaps.append(
            f"{counts['withheld']} compliance finding(s) "
            "were withheld because their supporting "
            "information could not be safely released."
        )

    return _deduplicate_lines(lines), gaps


def _risk(
    report,
    withheld: set[str],
    safe_refs: set[tuple[str, str]],
    pages: dict[str, int],
) -> tuple[RiskSummary | None, list[str]]:
    if report is None:
        return None, [
            "Risk assessment results are unavailable."
        ]

    adjusted = []

    for finding in report.findings:
        finding_id = f"risk:{finding.rule_id}"

        assessed = finding.outcome in {
            "triggered",
            "not_triggered",
            "not_applicable",
        }

        unavailable = (
            finding_id in withheld
            or (
                assessed
                and not _supported(
                    finding.evidence,
                    safe_refs,
                )
            )
        )

        if unavailable:
            adjusted.append(
                finding.model_copy(update={
                    "outcome": "needs_review",
                    "points": 0,
                    "evidence": [],
                    "detail": (
                        "Supporting information could "
                        "not be safely verified."
                    ),
                    "explanation": None,
                    "suggested_action": None,
                })
            )
        else:
            adjusted.append(finding)

    score = score_risks(adjusted)

    severity_order = {
        "high": 0,
        "medium": 1,
        "low": 2,
    }

    ordered = sorted(
        adjusted,
        key=lambda finding: (
            severity_order.get(
                finding.severity,
                3,
            ),
            -finding.points,
            finding.rule_id,
        ),
    )

    lines: list[SummaryLine] = []

    for finding in ordered:
        if finding.outcome != "triggered":
            continue

        text = (
            f"{finding.severity.upper()} risk: "
            f"{finding.rule_name}. "
            f"{finding.detail} "
            "Review the underlying provision and "
            "determine whether mitigation or "
            "contractual amendment is required."
        )

        lines.append(_line(
            text,
            finding.evidence,
            pages,
        ))

    assessed_count = score.triggered + score.not_triggered
    applicable_total = score.applicable_total if score.applicable_total is not None else score.rules_total
    rule_outcomes = []
    for finding in ordered:
        supported = _supported(finding.evidence, safe_refs)
        if finding.outcome == "not_applicable":
            reason = "Excluded by an explicitly configured, evidence-supported applicability condition."
        elif supported:
            reason = finding.detail
        elif finding.outcome == "unassessed":
            reason = "Required contractual information was not established in available evidence."
        else:
            reason = "Required evidence is missing, withheld or not sufficiently verified; review the original contract."
        rule_outcomes.append(RiskRuleSummary(
            rule_id=finding.rule_id, rule_name=finding.rule_name,
            outcome=finding.outcome, points=finding.points,
            reason=reason,
            citations=_cite(finding.evidence, pages) if supported else [],
        ))

    if score.level == "not_assessed":
        note = (
            "No configured risk rule could be reliably "
            "assessed. An overall contractual risk "
            "classification cannot be established."
        )

    elif not score.complete:
        note = (
            f"{assessed_count} of {applicable_total} "
            f"applicable risk rules were assessed "
            f"({score.coverage:.1%} coverage). "
            f"The recorded {score.level} classification "
            f"and {score.total_points} points represent "
            "only assessed rules. Unresolved provisions "
            "may introduce additional exposure."
        )

    else:
        note = (
            f"All {applicable_total} applicable risk "
            f"rules were assessed. The recorded risk "
            f"level is {score.level}, with "
            f"{score.total_points} risk points. "
            "This does not establish that every possible "
            "legal or commercial risk was examined."
        )

    if score.not_applicable:
        note += f" {score.not_applicable} configured rule(s) were excluded by evidence-supported applicability conditions."
    gaps: list[str] = []

    if score.unassessed:
        gaps.append(
            f"{score.unassessed} risk rule(s) could "
            "not be assessed from available evidence."
        )

    if score.needs_review:
        gaps.append(
            f"{score.needs_review} risk rule(s) "
            "require human review."
        )

    for item in rule_outcomes:
        if item.outcome in {"unassessed", "needs_review"}:
            gaps.append(risk_gap(item.rule_name, item.reason))

    return RiskSummary(
        level=score.level,
        total_points=score.total_points,
        coverage=score.coverage,
        complete=score.complete,
        note=note,
        lines=_deduplicate_lines(lines),
        rules_total=score.rules_total,
        applicable_total=applicable_total,
        not_applicable=score.not_applicable,
        rule_outcomes=rule_outcomes,
    ), gaps


def _group_facts(
    lines: list[SummaryLine],
) -> dict[str, list[SummaryLine]]:
    groups: dict[str, list[SummaryLine]] = {
        "parties": [],
        "commercial": [],
        "clauses": [],
        "obligations": [],
        "other": [],
    }

    commercial_prefixes = tuple(
        f"{label}:"
        for label in FACT_LABELS.values()
    )

    for line in lines:
        text = line.text

        if text.startswith("Party:"):
            groups["parties"].append(line)

        elif text.startswith(commercial_prefixes):
            groups["commercial"].append(line)

        elif text.startswith("Obligation of "):
            groups["obligations"].append(line)

        elif " clause:" in text:
            groups["clauses"].append(line)

        else:
            groups["other"].append(line)

    return groups


def _overview(
    key_facts: list[SummaryLine],
    compliance: list[SummaryLine],
    risk: RiskSummary | None,
    gaps: list[str],
) -> str:
    """Build an actionable overview without new model claims."""

    groups = _group_facts(key_facts)
    sections: list[str] = []

    if groups["parties"]:
        sections.append(
            "Contracting parties\n"
            + "\n".join(
                _inline(line)
                for line in groups["parties"]
            )
        )

    else:
        sections.append(
            "Contracting parties could not be established "
            "from the verified information."
        )

    commercial = groups["commercial"][
        :MAX_OVERVIEW_FACTS
    ]

    if commercial:
        sections.append(
            "Principal commercial terms\n"
            + "\n".join(
                _inline(line)
                for line in commercial
            )
        )

    clauses = groups["clauses"][
        :MAX_OVERVIEW_CLAUSES
    ]

    if clauses:
        sections.append(
            "Material contractual provisions\n"
            + "\n".join(
                _inline(line)
                for line in clauses
            )
        )

    obligations = groups["obligations"][
        :MAX_OVERVIEW_OBLIGATIONS
    ]

    if obligations:
        sections.append(
            "Recorded responsibilities\n"
            + "\n".join(
                _inline(line)
                for line in obligations
            )
        )

    if risk is not None:
        sections.append(
            "Risk assessment conclusion\n"
            + risk.note
        )

        if risk.lines:
            sections.append(
                "Priority recorded risk findings\n"
                + "\n".join(
                    _inline(line)
                    for line in risk.lines[
                        :MAX_OVERVIEW_RISKS
                    ]
                )
            )

    else:
        sections.append(
            "Risk assessment is unavailable."
        )

    exceptions = [
        line
        for line in compliance
        if line.text.startswith("Not met:")
    ]

    met_count = sum(
        line.text.startswith("Met:")
        for line in compliance
    )

    sections.append(
        "Compliance assessment\n"
        f"{met_count} released policy check(s) "
        f"were recorded as met and "
        f"{len(exceptions)} as not met. "
        "These results do not certify statutory compliance."
    )

    if exceptions:
        sections.append(
            "Recorded policy exceptions\n"
            + "\n".join(
                _inline(line)
                for line in exceptions[
                    :MAX_OVERVIEW_EXCEPTIONS
                ]
            )
        )

    actions: list[str] = []

    if not groups["parties"]:
        actions.append(
            "Confirm the contracting entities and "
            "their contractual roles."
        )

    if not groups["commercial"]:
        actions.append(
            "Establish principal commercial terms "
            "from the original agreement."
        )

    if risk is None or not risk.complete:
        actions.append(
            "Resolve outstanding risk checks before "
            "relying on the recorded classification."
        )

    if risk is not None and risk.lines:
        actions.append(
            "Review triggered risk findings and "
            "consider appropriate contractual mitigation."
        )

    if exceptions:
        actions.append(
            "Review recorded policy exceptions with "
            "the responsible legal or compliance team."
        )

    if gaps:
        actions.append(
            "Resolve the evidence and assessment gaps "
            "identified in the Verification section."
        )

    if not actions:
        actions.append(
            "Review material contractual terms and "
            "confirm responsibilities before relying "
            "on this automated assessment."
        )

    sections.append(
        "Required next actions\n"
        + "\n".join(
            f"- {action}"
            for action in _unique_strings(actions)
        )
    )

    if gaps:
        sections.append(
            "Assessment limitation\n"
            "The report contains unresolved information. "
            "Review the complete findings and verification "
            "limitations before making contractual decisions."
        )

    sections.append(
        "The executive overview highlights selected "
        "findings. Consult the complete report for all "
        "released provisions and obligations."
    )

    return "\n\n".join(sections)


def _overview_for_report(
    report: SummaryReport,
) -> str:
    page_by_label: dict[str, int] = {}

    lines = (
        list(report.key_facts)
        + list(report.compliance)
        + list(report.suggestions)
    )

    if report.risk is not None:
        lines.extend(report.risk.lines)

    for line in lines:
        for citation in line.citations:
            match = re.fullmatch(
                r"(E\d+)\s+p\.(\d+)",
                citation.strip(),
            )

            if match:
                page_by_label.setdefault(
                    match.group(1),
                    int(match.group(2)),
                )

    def replace(match: re.Match[str]) -> str:
        label = match.group(1)
        page = page_by_label.get(label)

        if page is None:
            return f"(Evidence {label})"

        return f"(Page {page}; {label})"

    return re.sub(
        r"\[(E\d+)\]",
        replace,
        report.overview,
    ).strip()


def _reader_facing_gap(
    item: str,
) -> str | None:
    item = reader_risk_gap(item)
    text = item.casefold()

    if "recommendations could not be generated" in text:
        return (
            "Recommendations could not be generated "
            "for this document."
        )

    if "withheld as suspicious" in text:
        return (
            "Some evidence passages were excluded "
            "by automated safety checks."
        )

    if (
        "step failed" in text
        and "results are missing" in text
    ):
        return (
            "Some analysis stages could not be "
            "completed."
        )

    if (
        "automated safety check" in text
        or "output guardrail" in text
    ):
        return (
            "Automated safety checks required "
            "parts of the analysis to be corrected "
            "or excluded."
        )

    return item


def render_markdown(report: SummaryReport) -> str:
    """Render released report data without additional inference."""

    def fmt(line: SummaryLine) -> str:
        evidence = (
            " | Evidence: "
            + "; ".join(line.citations)
            if line.citations
            else ""
        )

        return f"- {line.text}{evidence}"

    out = [
        "## Executive summary",
        "",
        _overview_for_report(report),
        "",
    ]

    verified = (
        report.status != "unverified"
        and report.verification_result != "fail"
    )

    if verified:
        groups = _group_facts(
            _deduplicate_lines(report.key_facts)
        )

        titles = (
            ("Contracting parties", "parties"),
            (
                "Commercial and legal terms",
                "commercial",
            ),
            (
                "Material contractual provisions",
                "clauses",
            ),
            (
                "Party-wise responsibilities",
                "obligations",
            ),
            (
                "Other verified information",
                "other",
            ),
        )

        if report.key_facts:
            out.extend([
                "## Key contract facts",
                "",
            ])

        for heading, key in titles:
            items = groups[key]

            if items:
                out.extend([
                    f"### {heading}",
                    "",
                    *[fmt(line) for line in items],
                    "",
                ])

        if report.compliance:
            out.extend([
                "## Compliance assessment",
                "",
                *[
                    fmt(line)
                    for line in _deduplicate_lines(
                        report.compliance
                    )
                ],
                "",
            ])

        if report.risk is not None:
            risk = report.risk

            if risk.level == "not_assessed":
                classification = "Not assessed"

            elif not risk.complete:
                classification = (
                    "Incomplete — minimum recorded "
                    f"level: {risk.level.title()}"
                )

            else:
                classification = risk.level.title()

            out.extend([
                "## Risk assessment",
                "",
                f"**Classification:** {classification}",
                f"**Recorded points:** {risk.total_points}",
                f"**Coverage:** {risk.coverage:.1%}",
                "",
                risk.note,
                "",
                *[
                    fmt(line)
                    for line in _deduplicate_lines(
                        risk.lines
                    )
                ],
                "",
            ])

        if report.risk is not None and report.risk.rule_outcomes:
            out.extend(["## What we checked in your contract", ""])
            for item in report.risk.rule_outcomes:
                citations = f" | Evidence: {', '.join(item.citations)}" if item.citations else ""
                out.append(f"- {risk_title(item.rule_name)}: {risk_outcome(item.outcome)} ({item.points} risk points). {risk_reason(item.reason)}{citations}")
            out.append("")

        if report.suggestions:
            out.extend([
                "## Potential issues requiring review",
                "",
                "These observations are not confirmed "
                "risk findings and are excluded from "
                "the deterministic risk score.",
                "",
                *[
                    fmt(line)
                    for line in _deduplicate_lines(
                        report.suggestions
                    )
                ],
                "",
            ])

    if report.could_not_confirm:
        gaps = [
            _reader_facing_gap(item)
            for item in report.could_not_confirm
        ]

        out.extend([
            "## Verification and assessment limitations",
            "",
            *[
                f"- {gap}"
                for gap in _unique_strings([
                    item for item in gaps if item
                ])
            ],
            "",
        ])

    out.extend([
        "## Disclaimer",
        "",
        report.disclaimer,
    ])

    return "\n".join(out)


class SummaryAgent(
    BaseAgent[SummaryInput, SummaryReport]
):
    name = "summary"

    description = (
        "Builds actionable contract summaries from "
        "verified evidence and governed rule findings"
    )

    input_schema = SummaryInput
    output_schema = SummaryReport

    async def execute(
        self,
        data: SummaryInput,
    ) -> SummaryReport:
        verification = data.verification

        if (
            data.document_id != data.analysis.document_id
            or data.document_id != verification.document_id
        ):
            raise ValueError(
                "Summary document identity mismatch"
            )

        for report in (
            data.compliance,
            data.risk,
        ):
            if (
                report is not None
                and report.document_id != data.document_id
            ):
                raise ValueError(
                    "Assessment report document mismatch"
                )

        pages = {
            evidence.label: evidence.page_number
            for evidence in data.context.evidence
        }

        projection = project_verified_analysis(
            data.analysis,
            verification,
        )

        verified = set(
            projection.retained_item_ids
        )

        gaps = (
            _extraction_gaps(data)
            + _item_gaps(
                data,
                set(projection.excluded_item_ids),
            )
        )

        if (
            verification.result == "fail"
            or not verification.semantic_checked
        ):
            gaps.append(
                "Substantive findings require successful "
                "semantic evidence verification before "
                "release."
            )

            report = SummaryReport(
                document_id=data.document_id,
                status="unverified",
                verification_result=verification.result,
                overview=UNVERIFIED_OVERVIEW,
                overview_source="template",
                key_facts=[],
                compliance=[],
                risk=None,
                suggestions=[],
                could_not_confirm=_unique_strings(gaps),
                disclaimer=DISCLAIMER,
                markdown="",
            )

            return report.model_copy(update={
                "markdown": render_markdown(report),
            })

        withheld = set(
            verification.withheld_finding_ids
        )

        safe_refs = _verified_refs(data.analysis, verified)
        if not data.verified_rule_recomputation:
            safe_refs -= _unverified_refs(data.analysis, verified)

        key_facts = _key_facts(
            data.analysis,
            verified,
            pages,
        )

        comp_lines, comp_gaps = _compliance(
            data.compliance,
            withheld,
            safe_refs,
            pages,
        )

        risk, risk_gaps = _risk(
            data.risk,
            withheld,
            safe_refs,
            pages,
        )

        candidate_ids = {
            item.item_id
            for item in verification.items
            if (
                item.kind == "candidate"
                and item.verdict == "verified"
                and item.item_id not in
                verification.withheld_item_ids
            )
        }

        candidates = (
            data.risk.candidates
            if data.risk is not None
            else []
        )

        suggestions = _deduplicate_lines([
            _line(
                f"{candidate.title}: "
                f"{candidate.description}",
                candidate.evidence,
                pages,
            )
            for index, candidate in enumerate(candidates)
            if f"candidate:{index}" in candidate_ids
        ])

        gaps.extend(comp_gaps)
        gaps.extend(risk_gaps)

        # Expose issue categories without copying
        # internal or potentially unsupported model text.
        gaps.extend(
            (
                "Verification requires further review: "
                + issue.code.replace("_", " ")
                + "."
            )
            for issue in verification.issues
            if issue.code not in REDUNDANT_ISSUES
        )

        if not key_facts:
            gaps.append(
                "No substantive contractual facts "
                "were available for the executive report."
            )

        gaps = _unique_strings(gaps)

        overview = _overview(
            key_facts,
            comp_lines,
            risk,
            gaps,
        )

        report = SummaryReport(
            document_id=data.document_id,
            status=(
                "ok_with_gaps"
                if gaps
                else "ok"
            ),
            verification_result=verification.result,
            overview=overview,
            overview_source="template",
            key_facts=key_facts,
            compliance=comp_lines,
            risk=risk,
            suggestions=suggestions,
            could_not_confirm=gaps,
            disclaimer=DISCLAIMER,
            markdown="",
        )

        logger.info(
            "Summary assembled: facts=%d compliance=%d "
            "risk_findings=%d suggestions=%d gaps=%d",
            len(key_facts),
            len(comp_lines),
            len(risk.lines) if risk else 0,
            len(suggestions),
            len(gaps),
        )

        return report.model_copy(update={
            "markdown": render_markdown(report),
        })
