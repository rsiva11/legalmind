
import asyncio

import app.agents.compliance.agent as compliance_module
import app.agents.risk.agent as risk_module
import app.agents.verification.agent as verification_module

from app.agents.compliance.agent import ComplianceAgent
from app.agents.compliance.schemas import ComplianceInput
from app.agents.risk.agent import RiskAgent
from app.agents.risk.schemas import RiskInput
from app.agents.verification.agent import VerificationAgent
from app.agents.verification.schemas import VerificationInput

from factories import (
    C_RULES,
    R_RULES,
    comp_report,
    good_analysis,
    make_context,
    risk_report,
)


def test_compliance_agent_loads_rules_when_omitted(monkeypatch):
    calls = 0

    def fake_loader():
        nonlocal calls
        calls += 1
        return C_RULES

    monkeypatch.setattr(compliance_module, "load_rules", fake_loader)

    result = asyncio.run(
        ComplianceAgent().run(
            ComplianceInput(
                document_id="d",
                analysis=good_analysis(),
            )
        )
    )

    assert result.status == "ok", result.error_type
    assert result.output is not None
    assert result.output.rules_evaluated == len(C_RULES)
    assert calls == 1


def test_compliance_agent_does_not_load_rules_when_supplied(monkeypatch):
    def unexpected_loader():
        raise AssertionError("Fallback loader should not be called")

    monkeypatch.setattr(compliance_module, "load_rules", unexpected_loader)

    result = asyncio.run(
        ComplianceAgent().run(
            ComplianceInput(
                document_id="d",
                analysis=good_analysis(),
                rules=[],
            )
        )
    )

    assert result.status == "ok", result.error_type
    assert result.output is not None
    assert result.output.rules_evaluated == 0


def test_risk_agent_loads_rules_when_omitted(monkeypatch):
    calls = 0

    def fake_loader():
        nonlocal calls
        calls += 1
        return R_RULES

    monkeypatch.setattr(risk_module, "load_risk_rules", fake_loader)

    result = asyncio.run(
        RiskAgent().run(
            RiskInput(
                document_id="d",
                analysis=good_analysis(),
                include_candidates=False,
            )
        )
    )

    assert result.status == "ok", result.error_type
    assert result.output is not None
    assert result.output.rules_evaluated == len(R_RULES)
    assert calls == 1


def test_risk_agent_does_not_load_rules_when_supplied(monkeypatch):
    def unexpected_loader():
        raise AssertionError("Fallback loader should not be called")

    monkeypatch.setattr(risk_module, "load_risk_rules", unexpected_loader)

    result = asyncio.run(
        RiskAgent().run(
            RiskInput(
                document_id="d",
                analysis=good_analysis(),
                rules=[],
                include_candidates=False,
            )
        )
    )

    assert result.status == "ok", result.error_type
    assert result.output is not None
    assert result.output.rules_evaluated == 0


def test_verification_loads_both_rule_sets_when_omitted(monkeypatch):
    compliance_calls = 0
    risk_calls = 0

    def fake_compliance_loader():
        nonlocal compliance_calls
        compliance_calls += 1
        return C_RULES

    def fake_risk_loader():
        nonlocal risk_calls
        risk_calls += 1
        return R_RULES

    monkeypatch.setattr(
        verification_module, "load_rules", fake_compliance_loader
    )
    monkeypatch.setattr(
        verification_module, "load_risk_rules", fake_risk_loader
    )

    analysis = good_analysis()

    result = asyncio.run(
        VerificationAgent().run(
            VerificationInput(
                document_id="d",
                context=make_context(),
                analysis=analysis,
                compliance=comp_report(analysis),
                risk=risk_report(analysis),
                include_semantic=False,
            )
        )
    )

    assert result.status == "ok", result.error_type
    assert result.output is not None
    assert result.output.result != "fail"
    assert compliance_calls == 1
    assert risk_calls == 1


def test_verification_does_not_load_rules_when_supplied(monkeypatch):
    def unexpected_loader():
        raise AssertionError("Fallback loader should not be called")

    monkeypatch.setattr(
        verification_module, "load_rules", unexpected_loader
    )
    monkeypatch.setattr(
        verification_module, "load_risk_rules", unexpected_loader
    )

    analysis = good_analysis()

    result = asyncio.run(
        VerificationAgent().run(
            VerificationInput(
                document_id="d",
                context=make_context(),
                analysis=analysis,
                compliance=comp_report(analysis),
                risk=risk_report(analysis),
                compliance_rules=C_RULES,
                risk_rules=R_RULES,
                include_semantic=False,
            )
        )
    )

    assert result.status == "ok", result.error_type
    assert result.output is not None
    assert result.output.result != "fail"
