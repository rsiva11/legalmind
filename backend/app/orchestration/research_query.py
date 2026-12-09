
"""Build bounded legal research queries from contract metadata."""

from app.agents.contract.schemas import ContractAnalysis
from app.knowledge.jurisdiction import jurisdiction_name


MAX_QUERY_CHARS = 500

PRIORITY_TOPICS = (
    "governing_law",
    "dispute_resolution",
    "termination",
    "liability",
    "indemnity",
    "data_protection",
    "payment",
    "confidentiality",
    "intellectual_property",
    "renewal",
    "warranties",
    "force_majeure",
    "notices",
)


def build_research_query(
    contract: ContractAnalysis,
    *,
    jurisdiction: str | None = None,
    contract_type: str | None = None,
) -> str:
    """Use controlled metadata rather than raw contractual text."""

    prefix = "Statutory requirements for contracts"

    if jurisdiction:
        prefix += (
            " in "
            + jurisdiction_name(jurisdiction)
        )

    if contract_type:
        prefix += (
            " ("
            + contract_type.replace("_", " ")
            + ")"
        )

    available = {
        clause.clause_type
        for clause in contract.clauses
    }

    topics = [
        topic.replace("_", " ")
        for topic in PRIORITY_TOPICS
        if topic in available
    ]

    if not topics:
        topics = [
            "contract validity",
            "termination",
            "governing law",
            "dispute resolution",
        ]

    query = prefix

    for index, topic in enumerate(topics):
        separator = ": " if index == 0 else ", "

        candidate = query + separator + topic

        if len(candidate) > MAX_QUERY_CHARS:
            break

        query = candidate

    if len(query) > MAX_QUERY_CHARS:
        raise ValueError(
            "Research query exceeds tool limit"
        )

    return query
