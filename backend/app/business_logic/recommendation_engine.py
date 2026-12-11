"""Prioritized, evidence-aware contract mitigation recommendations."""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from app.business_logic.statutory_reasoning import (
    build_statutory_review,
    statutory_review_action,
)

if TYPE_CHECKING:
    from app.orchestration.state import WorkflowState


Source = Literal["review", "finding"]

Priority = Literal[
    "critical",
    "high",
    "medium",
    "low",
]

PRIORITY_ORDER = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


ACTIONS: dict[str, str] = {
    "verification_failed": (
        "Do not rely on unsupported analysis findings. "
        "Arrange a manual review of the original contract "
        "or repeat the analysis after resolving verification issues."
    ),
    "items_withheld": (
        "Review withheld contractual information directly "
        "against the original agreement before relying on "
        "the assessment."
    ),
    "extraction_incomplete": (
        "Identify missing extraction stages and manually "
        "review the affected contractual provisions."
    ),
    "extraction_coverage_unknown": (
        "Confirm that all material contractual provisions "
        "were examined before relying on the assessment."
    ),
    "context_truncated": (
        "Review omitted document passages and perform "
        "targeted extraction of material provisions."
    ),
    "extraction_items_dropped": (
        "Confirm excluded contractual information against "
        "the original document and obtain supporting evidence."
    ),
    "high_severity_noncompliance": (
        "Escalate high-severity policy exceptions to the "
        "responsible legal and compliance teams."
    ),
    "compliance_needs_review": (
        "Assess unresolved policy requirements against "
        "the original contractual wording."
    ),
    "high_risk_level": (
        "Prioritize qualified legal review of material "
        "recorded risks and determine appropriate mitigation."
    ),
    "risk_assessment_incomplete": (
        "Resolve outstanding risk rules before relying "
        "on the overall contractual risk classification."
    ),
    "low_risk_coverage": (
        "Treat recorded risk as a lower bound. "
        "Perform targeted assessment of unresolved rules."
    ),
    "many_unresolved_rules": (
        "Review the complete agreement for unresolved "
        "policy and contractual requirements."
    ),
    "suspicious_document_content": (
        "Inspect excluded or suspicious document passages "
        "and establish their authenticity."
    ),
    "guardrail_intervention": (
        "Review affected findings against the original "
        "contract rather than relying on replaced text."
    ),
    "guardrail_failure": (
        "Arrange manual review because an automated "
        "safety check prevented completion."
    ),
    "step_skipped": (
        "Complete the missing analysis stages or arrange "
        "a targeted manual assessment."
    ),
    "candidate_risks_present": (
        "Investigate advisory risk observations separately "
        "from confirmed deterministic risk findings."
    ),
    "contract_expiring": (
        "Confirm the contractual expiry date, renewal "
        "requirements and applicable notice deadlines."
    ),
    "ambiguous_date": (
        "Confirm the intended contractual date format "
        "with the responsible parties."
    ),
    "escalation_error": (
        "Arrange manual review because the automated "
        "review assessment could not be completed."
    ),
}


REVIEW_PRIORITIES: dict[str, Priority] = {
    "verification_failed": "critical",
    "guardrail_failure": "critical",
    "escalation_error": "critical",
    "high_risk_level": "high",
    "high_severity_noncompliance": "high",
    "risk_assessment_incomplete": "high",
    "low_risk_coverage": "high",
    "extraction_incomplete": "high",
    "extraction_coverage_unknown": "high",
    "context_truncated": "high",
    "extraction_items_dropped": "high",
    "items_withheld": "high",
    "suspicious_document_content": "high",
    "contract_expiring": "high",
    "step_skipped": "high",
    "compliance_needs_review": "medium",
    "many_unresolved_rules": "medium",
    "guardrail_intervention": "medium",
    "candidate_risks_present": "medium",
    "ambiguous_date": "medium",
}


CATEGORY_ACTIONS: dict[str, str] = {
    "legal": (
        "Review the affected contractual provision, "
        "including rights, remedies, exceptions and "
        "potential amendment options with qualified counsel."
    ),
    "financial": (
        "Assess potential financial exposure, payment "
        "conditions, liability limits and the need for "
        "appropriate commercial protections."
    ),
    "operational": (
        "Review performance responsibilities, deadlines, "
        "dependencies and operational controls with the "
        "responsible contract owner."
    ),
    "compliance": (
        "Identify the applicable policy requirement, "
        "document the exception and obtain an appropriate "
        "compliance assessment."
    ),
    "business": (
        "Assess commercial exposure, allocation of "
        "responsibilities and potential negotiation options "
        "with the responsible business team."
    ),
}


TOPIC_ACTIONS: dict[str, str] = {
    "termination": (
        "Review termination triggers, notice requirements, "
        "cure periods and post-termination responsibilities."
    ),
    "confidentiality": (
        "Review confidentiality scope, permitted disclosures, "
        "protection measures and duration of obligations."
    ),
    "payment": (
        "Review amounts, currency, payment deadlines, "
        "invoicing conditions and dependencies."
    ),
    "liability": (
        "Assess liability limits, exclusions, exceptions "
        "and allocation of potential losses."
    ),
    "indemnity": (
        "Review indemnity triggers, covered losses, "
        "responsible parties, exclusions and claim procedures."
    ),
    "renewal": (
        "Confirm renewal conditions, applicable notice "
        "requirements and responsibility for monitoring deadlines."
    ),
    "governing_law": (
        "Confirm the expressly selected governing law "
        "and assess its interaction with applicable "
        "mandatory legal requirements."
    ),
    "dispute_resolution": (
        "Review dispute procedures, governing forum, "
        "venue, costs and escalation requirements."
    ),
    "intellectual_property": (
        "Review ownership, licensing rights, permitted "
        "use and restrictions on intellectual property."
    ),
    "force_majeure": (
        "Review qualifying events, notification duties, "
        "suspension rights and termination consequences."
    ),
    "data_protection": (
        "Assess contractual data-processing responsibilities, "
        "security requirements and incident-notification duties."
    ),
    "warranties": (
        "Review the scope, conditions, limitations "
        "and remedies associated with contractual warranties."
    ),
    "notices": (
        "Confirm notice methods, recipients, addresses "
        "and applicable delivery deadlines."
    ),
}


class Recommendation(BaseModel):
    """Backward-compatible recommendation with priority metadata."""

    code: str
    text: str
    source: Source

    ref: str | None = None

    priority: Priority = "medium"

    evidence_labels: list[str] = Field(
        default_factory=list,
    )

    statutory_source: str | None = None

    statutory_section: str | None = None

    statutory_page: int | None = None


def _normalize(value: str) -> str:
    return " ".join(
        value.split()
    ).casefold()


def _priority(severity: str) -> Priority:
    if severity == "high":
        return "high"

    if severity == "medium":
        return "medium"

    return "low"


def _evidence_labels(
    finding,
) -> list[str]:
    return list(dict.fromkeys(
        reference.label
        for reference in finding.evidence
    ))


def _topic_action(
    rule_name: str,
    category: str | None = None,
) -> str:
    """Choose a relevant review action without inventing terms."""

    normalized = _normalize(
        rule_name.replace("_", " ")
    )

    aliases = {
        "termination": ("termination", "cure period"),
        "confidentiality": ("confidentiality", "non disclosure"),
        "payment": ("payment", "invoice"),
        "liability": ("liability", "damages"),
        "indemnity": ("indemnity", "indemnification"),
        "renewal": ("renewal", "non renewal"),
        "governing_law": ("governing law",),
        "dispute_resolution": (
            "dispute",
            "arbitration",
            "jurisdiction",
        ),
        "intellectual_property": (
            "intellectual property",
            "copyright",
            "licence",
            "license",
        ),
        "force_majeure": ("force majeure",),
        "data_protection": ("data protection", "privacy"),
        "warranties": ("warranty", "warranties"),
        "notices": ("notice",),
    }

    # More specific topics take precedence over
    # general notice-related terminology.
    normalized = normalized.replace("-", " ")

    for topic, terms in aliases.items():
        if any(term in normalized for term in terms):
            return TOPIC_ACTIONS[topic]

    if category in CATEGORY_ACTIONS:
        return CATEGORY_ACTIONS[category]

    return (
        "Review the affected contractual wording and "
        "determine an appropriate corrective action "
        "with the responsible legal or business team."
    )


def _released_summary_available(
    state: "WorkflowState",
) -> bool:
    summary = state.summary
    verification = state.verification

    return bool(
        summary is not None
        and summary.status in {
            "ok",
            "ok_with_gaps",
        }
        and summary.verification_result in {
            "pass",
            "pass_with_warnings",
        }
        and verification is not None
        and verification.result != "fail"
        and verification.semantic_checked
        and summary.document_id == verification.document_id
        and summary.document_id == state.document_id
    )


def _finding_in_summary(
    finding,
    lines,
    prefix: str,
) -> bool:
    """Require correspondence with verification-filtered findings."""

    expected = _normalize(
        f"{prefix}: {finding.rule_name}. "
        f"{finding.detail}"
    )

    labels = set(
        _evidence_labels(finding)
    )

    if not labels:
        return False

    for line in lines:
        text = _normalize(line.text)

        if not text.startswith(expected):
            continue

        cited = {
            citation.split()[0]
            for citation in line.citations
            if citation.strip()
        }

        if labels.issubset(cited):
            return True

    return False


def _review_recommendations(
    state: "WorkflowState",
) -> list[Recommendation]:
    out: list[Recommendation] = []

    codes = list(
        dict.fromkeys(state.review_codes)
    )

    if (
        state.workflow == "full_analysis"
        and state.summary is not None
        and state.summary.status == "unverified"
        and "verification_failed" not in codes
    ):
        codes.append("verification_failed")

    if (
        state.workflow == "full_analysis"
        and state.summary is not None
        and state.summary.risk is not None
        and not state.summary.risk.complete
        and "risk_assessment_incomplete" not in codes
    ):
        codes.append(
            "risk_assessment_incomplete"
        )

    for code in codes:
        text = ACTIONS.get(code)

        if text is None:
            # Unknown review codes must not silently disappear.
            text = (
                "Resolve the outstanding review condition "
                "with the responsible reviewer before "
                "relying on the affected analysis."
            )

        out.append(
            Recommendation(
                code=code,
                text=text,
                source="review",
                priority=REVIEW_PRIORITIES.get(
                    code,
                    "high",
                ),
            )
        )

    return out


def _compliance_recommendations(
    state: "WorkflowState",
    withheld: set[str],
) -> list[Recommendation]:
    if (
        state.compliance is None
        or state.summary is None
        or state.compliance.document_id
        != state.document_id
    ):
        return []

    out: list[Recommendation] = []

    for finding in state.compliance.findings:
        finding_id = (
            f"compliance:{finding.rule_id}"
        )

        if finding_id in withheld:
            continue

        if finding.status == "non_compliant":
            if not _finding_in_summary(
                finding,
                state.summary.compliance,
                "Not met",
            ):
                continue

            action = _topic_action(
                finding.rule_name,
                "compliance",
            )

            out.append(
                Recommendation(
                    code="compliance:non_compliant",
                    text=(
                        f"Address policy exception "
                        f"'{finding.rule_name}'. "
                        f"{action} "
                        "Document the review outcome "
                        "and determine whether a policy "
                        "exception or contractual amendment "
                        "is appropriate."
                    ),
                    source="finding",
                    ref=finding.rule_id,
                    priority=_priority(
                        finding.severity
                    ),
                    evidence_labels=_evidence_labels(
                        finding
                    ),
                )
            )

        elif finding.status in {
            "needs_review",
            "not_found",
        }:
            out.append(
                Recommendation(
                    code=(
                        f"compliance:{finding.status}"
                    ),
                    text=(
                        f"Confirm the requirement "
                        f"'{finding.rule_name}' through "
                        "targeted document review. "
                        "The available evidence does not "
                        "establish a definitive outcome."
                    ),
                    source="finding",
                    ref=finding.rule_id,
                    priority=_priority(
                        finding.severity
                    ),
                )
            )

    return out


def _risk_recommendations(
    state: "WorkflowState",
    withheld: set[str],
) -> list[Recommendation]:
    if (
        state.risk is None
        or state.summary is None
        or state.summary.risk is None
        or state.risk.document_id
        != state.document_id
    ):
        return []

    out: list[Recommendation] = []

    ordered = sorted(
        state.risk.findings,
        key=lambda finding: (
            PRIORITY_ORDER.get(
                _priority(finding.severity),
                3,
            ),
            -finding.points,
            finding.rule_id,
        ),
    )

    for finding in ordered:
        finding_id = (
            f"risk:{finding.rule_id}"
        )

        if finding_id in withheld:
            continue

        if finding.outcome == "triggered":
            prefix = (
                f"{finding.severity.upper()} risk"
            )

            if not _finding_in_summary(
                finding,
                state.summary.risk.lines,
                prefix,
            ):
                continue

            action = _topic_action(
                finding.rule_name,
                finding.category,
            )

            out.append(
                Recommendation(
                    code="risk:triggered",
                    text=(
                        f"Mitigate the recorded "
                        f"'{finding.rule_name}' risk. "
                        f"{action} "
                        "Record the agreed mitigation "
                        "and reassess the residual exposure."
                    ),
                    source="finding",
                    ref=finding.rule_id,
                    priority=_priority(
                        finding.severity
                    ),
                    evidence_labels=_evidence_labels(
                        finding
                    ),
                )
            )

        elif finding.outcome in {
            "unassessed",
            "needs_review",
        }:
            out.append(
                Recommendation(
                    code=(
                        f"risk:{finding.outcome}"
                    ),
                    text=(
                        f"Resolve the unassessed risk rule "
                        f"'{finding.rule_name}'. "
                        "Locate the relevant contractual "
                        "evidence and confirm the rule "
                        "outcome before estimating exposure."
                    ),
                    source="finding",
                    ref=finding.rule_id,
                    priority=_priority(
                        finding.severity
                    ),
                )
            )

    return out


def _statutory_recommendations(
    state: "WorkflowState",
) -> list[Recommendation]:
    out: list[Recommendation] = []

    for reference in build_statutory_review(state):
        section = (
            f"{reference.provision_type.title()} "
            f"{reference.provision_number}"
        )

        out.append(
            Recommendation(
                code="statutory:applicability_review",
                text=statutory_review_action(
                    reference
                ),
                source="review",
                priority="medium",
                evidence_labels=(
                    reference.contract_evidence_labels
                ),
                statutory_source=(
                    reference.source_title
                ),
                statutory_section=section,
                statutory_page=reference.page_number,
            )
        )

    return out


def _deduplicate(
    recommendations: list[Recommendation],
) -> list[Recommendation]:
    """Deduplicate without merging unrelated rule identities."""

    unique: dict[
        tuple[str, str | None, str],
        Recommendation,
    ] = {}

    for recommendation in recommendations:
        identity = (
            recommendation.code,
            recommendation.ref,
            _normalize(
                recommendation.text
            ),
        )

        existing = unique.get(identity)

        if existing is None:
            unique[identity] = recommendation
            continue

        evidence = list(dict.fromkeys(
            existing.evidence_labels
            + recommendation.evidence_labels
        ))

        priority = min(
            (
                existing.priority,
                recommendation.priority,
            ),
            key=lambda value: (
                PRIORITY_ORDER[value]
            ),
        )

        unique[identity] = existing.model_copy(
            update={
                "priority": priority,
                "evidence_labels": evidence,
            }
        )

    return list(unique.values())


def recommend(
    state: "WorkflowState",
) -> list[Recommendation]:
    """Produce prioritized, verification-aware review actions."""

    out = _review_recommendations(state)

    if state.workflow != "full_analysis":
        return sorted(
            _deduplicate(out),
            key=lambda item: (
                PRIORITY_ORDER[item.priority]
            ),
        )

    # Do not generate substantive recommendations from
    # an unverified or unavailable summary.
    if not _released_summary_available(state):
        return sorted(
            _deduplicate(out),
            key=lambda item: (
                PRIORITY_ORDER[item.priority]
            ),
        )

    withheld = set(
        state.verification.withheld_finding_ids
    )

    out.extend(
        _risk_recommendations(
            state,
            withheld,
        )
    )

    out.extend(
        _compliance_recommendations(
            state,
            withheld,
        )
    )

    out.extend(
        _statutory_recommendations(state)
    )

    return sorted(
        _deduplicate(out),
        key=lambda item: (
            PRIORITY_ORDER[item.priority],
            0 if item.source == "review" else 1,
        ),
    )
