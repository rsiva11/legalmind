"""Coverage-aware contract, compliance and risk invariants."""
import pytest
from pydantic import ValidationError

from app.agents.contract.completeness import ExtractionCompleteness, ExtractionStageSummary
from app.agents.contract.schemas import ContractAnalysis, EvidenceRef, ExtractedFact
from app.business_logic.compliance_rules import evaluate_rule
from app.business_logic.risk_rules import evaluate_risks
from app.business_logic.scoring_engine import score_risks
from app.config import get_settings
from app.schemas.compliance import ComplianceRule
from app.schemas.risk import RiskRule


def contract(*, complete=True, notice=None):
    return ContractAnalysis(
        document_id='d1', evidence_labels=['E1'], context_truncated=False,
        completeness=ExtractionCompleteness(evidence_count=1, stages=[
            ExtractionStageSummary(stage=stage, status='completed')
            for stage in ('facts', 'clauses', 'obligations')
        ]) if complete else None,
        termination_notice=ExtractedFact(value=notice, evidence=[EvidenceRef(label='E1', quote=f'Termination requires {notice} notice.')]) if notice else None,
    )


def rule(cls=ComplianceRule, **kwargs):
    return cls(id='notice', name='Minimum termination notice', source='Synthetic test policy',
               severity='high', check='duration_at_least', field='termination_notice',
               value={'amount': 30, 'unit': 'days'}, **kwargs)


@pytest.mark.parametrize('notice,status', [('15 days','non_compliant'), ('30 days','compliant'), ('60 days','compliant')])
def test_duration_rule(notice, status):
    finding = evaluate_rule(rule(), contract(notice=notice))
    assert finding.status == status and finding.evidence


@pytest.mark.parametrize('complete,status', [(False,'needs_review'), (True,'not_found')])
def test_missing_evidence_never_claims_compliance(complete, status):
    finding = evaluate_rule(rule(), contract(complete=complete))
    assert finding.status == status and not finding.evidence


def test_invalid_evidence_label_rejected():
    with pytest.raises(ValidationError):
        EvidenceRef(label='invented', quote='This is a quotation.')


def test_extraction_metadata_mismatch_rejected():
    with pytest.raises(ValidationError):
        ContractAnalysis(document_id='d1', evidence_labels=['E1'], context_truncated=False,
                         completeness=ExtractionCompleteness(evidence_count=0))


def test_risk_score_unknown_is_not_low():
    r = rule(RiskRule, category='legal', points=40)
    findings = evaluate_risks(contract(complete=False), [r])
    result = score_risks(findings)
    assert findings[0].outcome == 'needs_review'
    assert (result.level, result.coverage, result.complete, result.total_points) == ('not_assessed', 0, False, 0)


def test_risk_score_uses_only_assessed_points(monkeypatch):
    s = get_settings()
    for name, value in [('risk_threshold_medium',20), ('risk_threshold_high',40), ('risk_threshold_critical',70)]:
        monkeypatch.setattr(s,name,value)
    r = rule(RiskRule, category='legal', points=40)
    findings = evaluate_risks(contract(notice='15 days'), [r])
    result = score_risks(findings)
    assert (result.level, result.total_points, result.coverage, result.complete) == ('high', 40, 1, True)
    with pytest.raises(ValueError, match='Duplicate'):
        score_risks(findings + findings)
