"""Conservative section-level statutory review references.

This module identifies potentially relevant statutory provisions.
It does not determine legal applicability, enforceability,
current legal validity or statutory compliance.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from app.agents.verification.projection import (
    project_verified_analysis,
)

if TYPE_CHECKING:
    from app.orchestration.state import WorkflowState


MAX_REFERENCES = 12
MAX_HEADING_LENGTH = 180

_SECTION_PATTERN = re.compile(
    r"^\s*(?:"
    r"(?P<kind>section|article)\s+"
    r"(?P<number>\d{1,5}[A-Z]?"
    r"(?:\([A-Za-z0-9]+\))*)"
    r"\s*[-.:–—]?\s+"
    r")"
    r"(?P<heading>[^\n]{3,180})$",
    flags=re.IGNORECASE | re.MULTILINE,
)


TOPIC_TERMS: dict[str, tuple[str, ...]] = {
    "termination": (
        "termination",
        "rescission",
        "repudiation",
        "breach of contract",
        "discharge of contract",
    ),
    "confidentiality": (
        "confidentiality",
        "confidential information",
        "trade secret",
        "non-disclosure",
    ),
    "payment": (
        "payment",
        "consideration",
        "remuneration",
        "compensation",
    ),
    "liability": (
        "liability",
        "damages",
        "compensation for breach",
        "loss or damage",
    ),
    "indemnity": (
        "indemnity",
        "indemnifier",
        "indemnified",
        "indemnification",
    ),
    "renewal": (
        "renewal",
        "extension of contract",
    ),
    "governing_law": (
        "governing law",
        "applicable law",
        "choice of law",
    ),
    "dispute_resolution": (
        "arbitration",
        "conciliation",
        "dispute resolution",
        "arbitral tribunal",
        "mediation",
    ),
    "intellectual_property": (
        "copyright",
        "patent",
        "trade mark",
        "trademark",
        "intellectual property",
        "licence",
        "license",
    ),
    "force_majeure": (
        "force majeure",
        "impossibility",
        "impossible",
        "frustration of contract",
    ),
    "data_protection": (
        "personal data",
        "data protection",
        "data fiduciary",
        "data processor",
        "data principal",
    ),
    "warranties": (
        "warranty",
        "warranties",
        "representation",
        "misrepresentation",
    ),
    "notices": (
        "notice",
        "notification",
        "service of notice",
    ),
}


class StatutoryReviewReference(BaseModel):
    """A source-grounded candidate for legal review."""

    source_id: str
    source_title: str
    source_url: str

    jurisdiction: str
    version_note: str | None = None

    provision_type: Literal["section", "article"]
    provision_number: str
    heading: str

    page_number: int
    chunk_index: int

    knowledge_label: str

    topics: list[str] = Field(
        default_factory=list,
    )

    contract_evidence_labels: list[str] = Field(
        default_factory=list,
    )

    status: Literal[
        "applicability_not_determined"
    ] = "applicability_not_determined"


def _normalize(value: str) -> str:
    return " ".join(
        value.casefold().split()
    )


def _contains_term(
    text: str,
    term: str,
) -> bool:
    return bool(
        re.search(
            rf"(?<!\w){re.escape(term)}(?!\w)",
            text,
            flags=re.IGNORECASE,
        )
    )


def _matched_topics(
    heading: str,
    available_topics: set[str],
) -> list[str]:
    """Match headings only; do not infer section applicability."""

    text = _normalize(heading)

    return sorted(
        topic
        for topic in available_topics
        if any(
            _contains_term(text, term)
            for term in TOPIC_TERMS.get(
                topic,
                (),
            )
        )
    )


def _contract_topics(
    state: "WorkflowState",
) -> dict[str, set[str]]:
    """Build review topics from retained contract items only."""

    if (
        state.contract is None
        or state.verification is None
        or state.verification.result == "fail"
        or not state.verification.semantic_checked
    ):
        return {}

    projection = project_verified_analysis(
        state.contract,
        state.verification,
    )

    topics: dict[str, set[str]] = defaultdict(set)

    for clause in projection.analysis.clauses:
        topics[clause.clause_type].update(
            reference.label
            for reference in clause.evidence
        )

    field_topics = {
        "payment_terms": "payment",
        "termination_notice": "termination",
        "breach_cure_period": "termination",
        "non_renewal_notice": "renewal",
        "governing_law": "governing_law",
    }

    for field, topic in field_topics.items():
        fact = getattr(
            projection.analysis,
            field,
            None,
        )

        if fact is not None:
            topics[topic].update(
                reference.label
                for reference in fact.evidence
            )

    return dict(topics)


def build_statutory_review(
    state: "WorkflowState",
) -> list[StatutoryReviewReference]:
    """Identify explicit section headings for targeted review."""

    if state.workflow != "full_analysis":
        return []

    if (
        not state.jurisdiction
        or state.research is None
        or state.research.status != "found"
        or not state.research.passages
    ):
        return []

    topics = _contract_topics(state)

    if not topics:
        return []

    available_topics = set(topics)

    references: dict[
        tuple[str, str, str],
        StatutoryReviewReference,
    ] = {}

    for passage in state.research.passages:
        if (
            passage.jurisdiction.upper()
            != state.jurisdiction.upper()
        ):
            continue

        for match in _SECTION_PATTERN.finditer(
            passage.text
        ):
            kind = match.group("kind").lower()
            number = match.group("number").upper()

            heading = " ".join(
                match.group("heading").split()
            ).strip(" .–—")

            if (
                not heading
                or len(heading) > MAX_HEADING_LENGTH
            ):
                continue

            matched = _matched_topics(
                heading,
                available_topics,
            )

            if not matched:
                continue

            evidence_labels = sorted({
                label
                for topic in matched
                for label in topics[topic]
            })

            identity = (
                passage.source_id,
                kind,
                number,
            )

            if identity in references:
                continue

            references[identity] = (
                StatutoryReviewReference(
                    source_id=passage.source_id,
                    source_title=passage.source_title,
                    source_url=passage.source_url,
                    jurisdiction=passage.jurisdiction,
                    version_note=passage.version_note,
                    provision_type=kind,
                    provision_number=number,
                    heading=heading,
                    page_number=passage.page_number,
                    chunk_index=passage.chunk_index,
                    knowledge_label=passage.label,
                    topics=matched,
                    contract_evidence_labels=(
                        evidence_labels
                    ),
                )
            )

    ordered = sorted(
        references.values(),
        key=lambda reference: (
            -len(reference.topics),
            reference.source_title.casefold(),
            reference.page_number,
            reference.provision_number,
        ),
    )

    return ordered[:MAX_REFERENCES]


def statutory_review_action(
    reference: StatutoryReviewReference,
) -> str:
    """Produce an explicitly qualified legal-review instruction."""

    topics = ", ".join(
        topic.replace("_", " ")
        for topic in reference.topics
    )

    provision = (
        f"{reference.provision_type.title()} "
        f"{reference.provision_number}"
    )

    evidence = ", ".join(
        reference.contract_evidence_labels
    )

    return (
        f"Review {provision} of "
        f"{reference.source_title} "
        f"(retrieved page {reference.page_number}) "
        f"in connection with the contract's "
        f"{topics} provisions. "
        f"Contract evidence: {evidence}. "
        "Confirm the current statutory text, territorial "
        "scope, commencement, exceptions and applicability "
        "before drawing a legal conclusion."
    )
