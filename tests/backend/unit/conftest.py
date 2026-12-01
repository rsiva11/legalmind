import pytest

from app.config import Settings, get_settings

# Settings the tests assume. They are pinned to the defaults in config.py,
# so a local .env (for example KNOWLEDGE_MIN_SCORE=0.80) cannot change test results.
PINNED = (
    "knowledge_min_score", "knowledge_top_k", "knowledge_context_max_chars", "knowledge_allowed_jurisdictions",
    "retrieval_min_score", "retrieval_top_k", "context_max_chars",
    "analysis_context_max_chars", "analysis_top_k_per_query",
    "chunk_max_chars", "chunk_overlap_chars",
    "escalation_min_risk_coverage", "escalation_max_unresolved_share",
    "risk_threshold_medium", "risk_threshold_high", "risk_threshold_critical",
    "request_token_budget", "analysis_token_budget",
    "tool_max_calls_per_request", "tool_timeout_seconds",
    "llm_reasoning_effort", "llm_max_tokens", "llm_temperature","review_hold_flagged",
    "dev_user_api_key", "dev_reviewer_api_key", "enable_dev_endpoints",
    "upload_dir", "max_upload_mb", "allowed_extensions", "max_concurrent_ingestions",
    "document_ready_timeout_seconds", "document_ready_poll_seconds",
)


@pytest.fixture(autouse=True)
def pin_settings(monkeypatch):
    settings = get_settings()
    for name in PINNED:
        field = Settings.model_fields.get(name)
        if field is not None:
            monkeypatch.setattr(settings, name, field.default)