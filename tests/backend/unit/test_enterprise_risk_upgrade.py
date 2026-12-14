from types import SimpleNamespace
import pytest

from app.agents.contract.schemas import ContractAnalysis, ExtractedFact, EvidenceRef
from app.business_logic.compliance_rules import parse_duration_days
from app.business_logic.risk_rules import evaluate_risks
from app.business_logic.scoring_engine import score_risks
from app.schemas.risk import RiskRule, RiskFinding
from app.agents.summary.agent import _risk, _verified_refs, _unverified_refs
from app.agents.contract.schemas import ExtractedClause
from app.agents.risk.recovery import _select_context
from app.schemas.document import BuiltContext, EvidenceItem, RetrievedChunk, RetrievalResult


def fact(value):
    return ExtractedFact(value=value, evidence=[EvidenceRef(label="E1", quote=value)])


def analysis(**kwargs):
    return ContractAnalysis(document_id="d", evidence_labels=["E1"],
                            context_truncated=False, **kwargs)


def rule(**kwargs):
    return RiskRule(id="r1", name="Renewal notice", category="legal",
                    severity="medium", points=20, check="duration_at_least",
                    field="non_renewal_notice", value={"amount": 30, "unit": "days"}, **kwargs)


def test_equivalent_and_compound_durations():
    assert parse_duration_days("one year (12 months)")[0] == pytest.approx(365.25)
    assert parse_duration_days("twenty-five days")[0] == 25
    assert parse_duration_days("thirty (30) days")[0] == 30


@pytest.mark.parametrize("value", ["30 to 60 days", "30–60 days", "30- 60 days", "30 or 60 days",
                                 "30 business days", "30 days or 60 days", "one hundred days",
                                 "-30 days", "expires on 31 December 2027"])
def test_ambiguous_duration_remains_unresolved(value):
    assert parse_duration_days(value)[0] is None


def test_applicability_requires_explicit_evidence_and_configuration():
    configured = rule(not_applicable_values=["This agreement does not renew"])
    a = analysis(non_renewal_notice=fact("This agreement does not renew"))
    assert evaluate_risks(a, [configured])[0].outcome == "not_applicable"
    assert evaluate_risks(a, [rule()])[0].outcome == "needs_review"
    assert evaluate_risks(analysis(), [configured])[0].outcome in {"unassessed", "needs_review"}


def finding(id_, outcome, evidence=True):
    return RiskFinding(rule_id=id_, rule_name=id_, category="legal", source="test",
                       severity="medium", points=20 if outcome == "triggered" else 0,
                       outcome=outcome, detail="Test rule outcome",
                       evidence=[EvidenceRef(label="E1", quote="30 days")] if evidence else [])


def test_applicable_coverage_and_all_excluded():
    good = finding("a", "not_triggered")
    excluded = finding("b", "not_applicable")
    missing = finding("c", "needs_review", False)
    assert score_risks([good, excluded]).coverage == 1.0
    assert score_risks([good, excluded]).complete
    assert score_risks([good, excluded, missing]).coverage == 0.5
    assert not score_risks([excluded]).complete
    assert score_risks([excluded]).level == "not_assessed"
    with pytest.raises(ValueError):
        score_risks([finding("a", "not_applicable", False)])


def test_verified_shared_evidence_can_support_recomputed_rule():
    a = analysis(payment_terms=fact("30 days"), clauses=[ExtractedClause(
        clause_type="payment", summary="Unverified interpretation", evidence=fact("30 days").evidence)])
    verified = {"fact:payment_terms"}
    refs = _verified_refs(a, verified)
    assert refs & _unverified_refs(a, verified)
    report = SimpleNamespace(findings=[finding("a", "not_triggered")])
    summary, _ = _risk(report, set(), refs, {"E1": 1})
    assert summary.coverage == 1.0
    assert summary.rule_outcomes[0].outcome == "not_triggered"
    withheld, _ = _risk(report, {"risk:a"}, refs, {"E1": 1})
    assert withheld.coverage == 0.0


def test_recovery_preserves_evidence_identity():
    old = EvidenceItem(label="E4", document_id="d", chunk_index=2,
                       page_number=1, text="Existing payment terms", score=0.9)
    context = BuiltContext(text="existing", evidence=[old], truncated=False)
    chunks = [RetrievedChunk(document_id="d", chunk_index=2,
                             page_number=1, text=old.text, score=0.8),
              RetrievedChunk(document_id="d", chunk_index=8,
                             page_number=3, text="New evidence", score=0.7)]
    result = RetrievalResult(question="static", found=True, chunks=chunks)
    recovered = _select_context(context, [result], "d")
    assert [item.label for item in recovered.evidence] == ["E4", "E5"]
    assert recovered.evidence[0] == old
    with pytest.raises(ValueError, match="Recovery document mismatch"):
        _select_context(context, [result.model_copy(update={
            "chunks": [chunks[1].model_copy(update={"document_id": "other"})],
        })], "d")
