from app.schemas.review import Priority

HIGH_PRIORITY_CODES = frozenset({
    "verification_failed", "high_severity_noncompliance", "high_risk_level",
    "suspicious_document_content", "guardrail_failure", "contract_expiring", "escalation_error",
})


def priority_for(codes: list[str]) -> Priority:
    return "high" if HIGH_PRIORITY_CODES & set(codes) else "normal"


def allowed_decisions(workflow: str) -> frozenset[str]:
    """A reviewer can edit an analysis report, but not rewrite a model-written answer: only accept or reject it."""
    if workflow == "full_analysis":
        return frozenset({"approve", "reject", "modify"})
    return frozenset({"approve", "reject"})