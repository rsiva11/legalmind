import importlib

import pytest

MODULES = [
    "app.agents.base_agent",
    "app.agents.legal_assistant.agent",
    "app.agents.contract.agent",
    "app.agents.compliance.agent",
    "app.agents.risk.agent",
    "app.agents.verification.agent",
    "app.agents.summary.agent",
    "app.agents.document_qa.agent",
    "app.business_logic.compliance_rules",
    "app.business_logic.risk_rules",
    "app.business_logic.scoring_engine",
    "app.knowledge.analysis_retrieval",
    "app.knowledge.context_builder",
    "app.knowledge.citation_manager",
    "app.orchestration.router",
    "app.orchestration.state",
    "app.main",
    "app.orchestration.execution_context",
    "app.orchestration.workflow",
    "app.orchestration.task_manager",
    "app.orchestration.orchestrator",
    "app.database.repositories.job_repository",
    "app.guardrails.result",
    "app.guardrails.output_guardrail",
    "app.guardrails.guardrail_manager",
    "app.guardrails.prompt_injection",
    "app.guardrails.pii_guardrail",
    "app.guardrails.input_guardrail",
    "app.guardrails.document_guardrail",
    "app.guardrails.retrieval_guardrail",
    "app.guardrails.compliance_guardrail",
    "app.guardrails.risk_guardrail",
    "app.guardrails.tool_guardrail",
    "app.business_logic.contract_rules",
    "app.business_logic.escalation_rules",
    "app.business_logic.recommendation_engine",

    "app.schemas.knowledge",
    "app.knowledge.knowledge_manifest",
    "app.knowledge.knowledge_store",
    "app.knowledge.knowledge_context",
    "app.knowledge.knowledge_ingestion",
    "app.knowledge.knowledge_retrieval",
    "app.knowledge.knowledge_tools",
    "app.agents.research.agent",

    "app.schemas.review",
    "app.human_review.review_rules",
    "app.human_review.release",
    "app.human_review.review_service",
    "app.database.repositories.review_repository",

    "app.core.security",
    "app.dependencies",
    "app.api.router",
    "app.api.v1.analysis",
    "app.api.v1.review",
    "app.api.v1.dev",
    "app.human_review.approval_service",

    "app.models.contract",
    "app.schemas.contract",
    "app.database.repositories.contract_repository",
    "app.services.document_processor",
    "app.services.document_service",
    "app.api.v1.documents",
]


@pytest.mark.parametrize("module", MODULES)
def test_module_imports(module):
    importlib.import_module(module)