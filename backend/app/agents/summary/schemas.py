from typing import Literal

from pydantic import BaseModel, Field

from app.agents.compliance.schemas import ComplianceReport
from app.agents.contract.schemas import ContractAnalysis
from app.agents.risk.schemas import RiskReport
from app.agents.verification.schemas import VerificationReport
from app.schemas.document import BuiltContext
from app.schemas.risk import Outcome, RiskLevel


class SummaryInput(BaseModel):
    document_id: str
    context: BuiltContext
    analysis: ContractAnalysis
    verification: VerificationReport
    compliance: ComplianceReport | None = None
    risk: RiskReport | None = None
    include_overview: bool = True
    verified_rule_recomputation: bool = False


class OverviewDraft(BaseModel):
    """What the LLM produces. Code validates it before it is shown."""

    overview: str = Field(min_length=20, max_length=700)


class SummaryLine(BaseModel):
    text: str
    citations: list[str] = []  # for example "E2 p.3"


class RiskRuleSummary(BaseModel):
    rule_id: str
    rule_name: str
    outcome: Outcome
    points: int = Field(ge=0)
    reason: str
    citations: list[str] = Field(default_factory=list)


class RiskSummary(BaseModel):
    level: RiskLevel
    total_points: int
    coverage: float
    complete: bool
    note: str
    lines: list[SummaryLine]
    rules_total: int | None = Field(default=None, ge=0)
    applicable_total: int | None = Field(default=None, ge=0)
    not_applicable: int = Field(default=0, ge=0)
    rule_outcomes: list[RiskRuleSummary] = Field(default_factory=list)


class SummaryReport(BaseModel):
    document_id: str
    status: Literal["ok", "ok_with_gaps", "unverified"]
    verification_result: str
    overview: str
    overview_source: Literal["model", "template", "reviewer"]
    key_facts: list[SummaryLine]
    compliance: list[SummaryLine]
    risk: RiskSummary | None
    suggestions: list[SummaryLine]
    could_not_confirm: list[str]
    disclaimer: str
    markdown: str