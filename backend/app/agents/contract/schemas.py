
"""Contract extraction and evidence-grounded analysis schemas."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.document import BuiltContext


MIN_QUOTE_LENGTH = 3
TARGET_QUOTE_LENGTH = 300
MAX_QUOTE_LENGTH = 900
MAX_EVIDENCE_REFS = 3


# Must match CLAUSE_KEYWORDS in
# ingestion/metadata_extractor.py.
ClauseType = Literal[
    "termination",
    "confidentiality",
    "payment",
    "liability",
    "indemnity",
    "renewal",
    "governing_law",
    "dispute_resolution",
    "intellectual_property",
    "force_majeure",
    "data_protection",
    "warranties",
    "notices",
]


class EvidenceRef(BaseModel):
    """An intact quotation referencing document evidence."""

    label: str = Field(
        pattern=r"^E\d+$",
        description="Evidence label, for example E1",
    )

    quote: str = Field(
        min_length=MIN_QUOTE_LENGTH,
        max_length=MAX_QUOTE_LENGTH,
        description=(
            "Exact contiguous quotation copied from "
            "the referenced evidence. Prefer 40-150 "
            "characters and normally remain below 300. "
            "Longer quotations are permitted only when "
            "necessary to preserve complete support."
        ),
    )

    @field_validator("quote")
    @classmethod
    def validate_quote(
        cls,
        value: str,
    ) -> str:
        """Reject empty quotations without modifying text."""

        if len(value.strip()) < MIN_QUOTE_LENGTH:
            raise ValueError(
                "Evidence quotation contains "
                "insufficient substantive text"
            )

        return value


EvidenceRefs = Annotated[
    list[EvidenceRef],
    Field(
        min_length=1,
        max_length=MAX_EVIDENCE_REFS,
    ),
]


class ExtractedFact(BaseModel):
    """A contractual fact supported by evidence."""

    value: str = Field(
        max_length=300,
        description=(
            "The fact as written in the document"
        ),
    )

    evidence: EvidenceRefs


class Party(BaseModel):
    """An identified contracting party."""

    name: str = Field(
        max_length=200,
    )

    role: str | None = Field(
        default=None,
        description=(
            "Role as written, e.g. Client "
            "or Disclosing Party"
        ),
    )

    evidence: EvidenceRefs


class ExtractedClause(BaseModel):
    """A material contractual provision."""

    clause_type: ClauseType

    summary: str = Field(
        max_length=500,
        description=(
            "Neutral summary using only the evidence"
        ),
    )

    evidence: EvidenceRefs


class Obligation(BaseModel):
    """An expressly stated contractual responsibility."""

    obligated_party: str = Field(
        max_length=200,
    )

    action: str = Field(
        max_length=400,
    )

    deadline: str | None = Field(
        default=None,
        description=(
            "Deadline as written, or null "
            "if none is stated"
        ),
    )

    evidence: EvidenceRefs


class ContractFactsExtraction(BaseModel):
    """Stage-specific extraction of parties and facts."""

    parties: list[Party] = Field(
        default_factory=list,
        max_length=10,
    )

    effective_date: ExtractedFact | None = None

    term_or_expiry: ExtractedFact | None = None

    termination_notice: ExtractedFact | None = None

    breach_cure_period: ExtractedFact | None = None

    non_renewal_notice: ExtractedFact | None = None

    payment_terms: ExtractedFact | None = None

    governing_law: ExtractedFact | None = None


class ContractClausesExtraction(BaseModel):
    """Stage-specific extraction of material clauses."""

    clauses: list[ExtractedClause] = Field(
        default_factory=list,
        max_length=20,
    )


class ContractObligationsExtraction(BaseModel):
    """Stage-specific extraction of contractual duties."""

    obligations: list[Obligation] = Field(
        default_factory=list,
        max_length=15,
    )


class ContractExtraction(
    ContractFactsExtraction,
    ContractClausesExtraction,
    ContractObligationsExtraction,
):
    """Combined structured contract extraction."""


class ContractAnalysisInput(BaseModel):
    """Document evidence supplied to the contract agent."""

    document_id: str

    context: BuiltContext

    focus: list[ClauseType] | None = None


class ContractAnalysis(ContractExtraction):
    """Grounded contract extraction and execution metadata."""

    document_id: str

    evidence_labels: list[str]

    context_truncated: bool

    dropped_unverified: int = Field(
        default=0,
        ge=0,
    )
