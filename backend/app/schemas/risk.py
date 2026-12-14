from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.agents.contract.schemas import EvidenceRef
from app.schemas.compliance import ComplianceRule, Severity

RiskCategory = Literal["legal", "financial", "operational", "compliance", "business"]
Outcome = Literal["triggered", "not_triggered", "unassessed", "needs_review", "not_applicable"]
RiskLevel = Literal["not_assessed", "low", "medium", "high", "critical"]


class RiskRule(ComplianceRule):
    category: RiskCategory
    points: int = Field(gt=0, le=100)
    # Opt-in, governed exact values of this rule's own extracted fact.
    # Missing evidence is NEVER a reason for exclusion.
    not_applicable_values: list[str] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_applicability(self):
        from app.utils.text_utils import norm
        if self.not_applicable_values:
            if self.field is None or self.check == "clause_present":
                raise ValueError("Applicability values require a fact-based risk rule")
            values = [norm(value) for value in self.not_applicable_values]
            if any(not value or len(value) > 300 for value in values):
                raise ValueError("Invalid not_applicable value")
            if len(values) != len(set(values)):
                raise ValueError("Duplicate not_applicable values")
        return self


class RiskFinding(BaseModel):
    rule_id: str
    rule_name: str
    category: RiskCategory
    source: str
    severity: Severity
    points: int  # points counted: the rule's points if triggered, else 0
    outcome: Outcome
    detail: str
    evidence: list[EvidenceRef] = []


class RiskScore(BaseModel):
    total_points: int
    level: RiskLevel
    triggered: int
    not_triggered: int
    unassessed: int
    needs_review: int
    rules_total: int
    coverage: float  # share of rules that could be assessed
    complete: bool  # True only if every rule was assessed
    by_category: dict[str, int]
    not_applicable: int = Field(default=0, ge=0)
    # None preserves compatibility with historical persisted scores.
    applicable_total: int | None = Field(default=None, ge=0)