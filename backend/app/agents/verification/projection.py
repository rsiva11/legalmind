"""Fail-closed projection of contract findings for deterministic evaluation."""

from dataclasses import dataclass

from app.agents.contract.schemas import ContractAnalysis
from app.agents.verification.schemas import VerificationReport

FACT_FIELDS = (
    "effective_date", "term_or_expiry", "termination_notice",
    "breach_cure_period", "non_renewal_notice", "payment_terms",
    "governing_law",
)

COLLECTIONS = (("party", "parties"), ("clause", "clauses"),
               ("obligation", "obligations"))


@dataclass(frozen=True)
class VerifiedProjection:
    analysis: ContractAnalysis
    retained_item_ids: tuple[str, ...]
    excluded_item_ids: tuple[str, ...]


def project_verified_analysis(
    analysis: ContractAnalysis,
    verification: VerificationReport,
) -> VerifiedProjection:
    """Build a detached projection; IDs always refer to the original analysis.

    Candidate risks are not contract items and are handled separately.
    A failed or non-semantic report cannot authorize any contract item.
    """
    if analysis.document_id != verification.document_id:
        raise ValueError("Verification document mismatch")

    expected = {
        f"fact:{field}": "fact"
        for field in FACT_FIELDS if getattr(analysis, field) is not None
    }
    for kind, field in COLLECTIONS:
        expected.update({f"{kind}:{i}": kind
                         for i in range(len(getattr(analysis, field)))})

    verdicts = {}
    for item in verification.items:
        if item.item_id in verdicts:
            raise ValueError("Duplicate verification item ID")
        verdicts[item.item_id] = item.verdict
        if item.kind == "candidate":
            if not item.item_id.startswith("candidate:"):
                raise ValueError("Verification item kind mismatch")
        elif expected.get(item.item_id) != item.kind:
            raise ValueError("Unknown or mismatched verification item")

    withheld = set(verification.withheld_item_ids)
    eligible = verification.result != "fail" and verification.semantic_checked
    retained = []
    excluded = []

    def keep(item_id: str) -> bool:
        accepted = (eligible and verdicts.get(item_id) == "verified"
                    and item_id not in withheld)
        (retained if accepted else excluded).append(item_id)
        return accepted

    projected = analysis.model_copy(deep=True)
    for field in FACT_FIELDS:
        if getattr(projected, field) is not None and not keep(f"fact:{field}"):
            setattr(projected, field, None)
    for kind, field in COLLECTIONS:
        setattr(projected, field, [item for i, item in enumerate(getattr(projected, field))
                                  if keep(f"{kind}:{i}")])

    return VerifiedProjection(projected, tuple(retained), tuple(excluded))
