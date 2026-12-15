
from functools import lru_cache
import math
from urllib.parse import urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "LegalMind"
    app_env: str = "development"
    log_level: str = "INFO"

    mongodb_uri: str = Field(default="", repr=False)
    mongodb_db_name: str = "legalmind"
    mongodb_connect_timeout_seconds: float = Field(default=15.0, ge=1.0, le=120.0)
    database_init_timeout_seconds: float = Field(default=180.0, ge=10.0, le=600.0)

    groq_api_key: str = Field(default="", repr=False)
    jwt_secret_key: str = Field(default="", repr=False)

    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    users_collection: str = "users"

    upload_dir: str = "uploads"
    max_upload_mb: int = 10
    allowed_extensions: list[str] = [
        ".pdf",
        ".docx",
        ".txt",
    ]

    chunk_max_chars: int = 1200
    chunk_overlap_chars: int = 150

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimensions: int = 384
    embedding_batch_size: int = 32

    chunks_collection: str = "chunks"
    vector_index_name: str = "chunk_vector_index"

    retrieval_top_k: int = 5
    retrieval_min_score: float = 0.0

    context_max_chars: int = 6000

    groq_model: str = "openai/gpt-oss-120b"
    groq_native_contract_schema: bool = False
    # Bound provider execution, FIFO admission, and all attempts together.
    groq_timeout_seconds: float = Field(default=30.0, gt=0, le=120)
    groq_admission_timeout_seconds: float = Field(default=65.0, ge=0, le=300)
    groq_retry_timeout_seconds: float = Field(default=60.0, gt=0, le=300)
    groq_call_timeout_seconds: float = Field(default=120.0, gt=0, le=600)
    groq_max_retries: int = Field(default=2, ge=0, le=5)

    llm_temperature: float = 0.1
    llm_max_tokens: int = 1024

    request_token_budget: int = 20000

    policies_dir: str = "../data/company_policies"

    risk_rules_dir: str = "../data/risk_rules"
    rule_registry_dir: str = "../data/rule_registry"

    risk_threshold_medium: int = 20
    risk_threshold_high: int = 40
    risk_threshold_critical: int = 70

    analysis_top_k_per_query: int = 3
    analysis_context_max_chars: int = 12000
    risk_fact_recovery_enabled: bool = True
    analysis_token_budget: int = 40000

    jobs_collection: str = "jobs"
    workflow_timeout_seconds: float = 300.0
    max_concurrent_jobs: int = 2

    # Run independent semantic verification batches
    # concurrently without changing verification rules.
    verification_max_parallel_batches: int = Field(
        default=2,
        ge=1,
        le=4,
    )

    tool_max_calls_per_request: int = 5
    tool_timeout_seconds: float = 10.0

    escalation_min_risk_coverage: float = 0.5
    escalation_max_unresolved_share: float = 0.5

    knowledge_dir: str = "../data/legal_knowledge"
    knowledge_collection: str = "knowledge_chunks"
    knowledge_vector_index_name: str = (
        "knowledge_vector_index"
    )
    knowledge_allowed_jurisdictions: list[str] = [
        "India",
    ]
    knowledge_top_k: int = 4
    knowledge_min_score: float = 0.0
    knowledge_context_max_chars: int = 6000

    llm_reasoning_effort: str | None = None

    # Must match the provider's actual provisioned TPM.
    # Zero disables only the local token limiter.
    groq_tpm_limit: int = Field(default=8000, ge=0)
    groq_tpm_safety: float = Field(default=0.9, gt=0, le=1)

    reviews_collection: str = "reviews"
    review_hold_flagged: bool = True

    dev_user_api_key: str = Field(default="", repr=False)
    dev_reviewer_api_key: str = Field(default="", repr=False)
    enable_dev_endpoints: bool = False

    documents_collection: str = "documents"
    max_concurrent_ingestions: int = 1
    document_ready_timeout_seconds: float = 60.0
    document_ready_poll_seconds: float = 2.0

    otel_enabled: bool = True
    otel_otlp_endpoint: str | None = None
    otel_prometheus_enabled: bool = True
    # Empty disables the raw scrape endpoint; never accept anonymous scrapes.
    metrics_scrape_token_file: str = ""

    jaeger_query_url: str = "http://127.0.0.1:16687"
    jaeger_query_timeout_seconds: float = 5.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    @property
    def development_access_enabled(self) -> bool:
        """Only an explicitly enabled development environment permits diagnostics."""
        return self.app_env == "development" and self.enable_dev_endpoints

    def validate_development_access(self) -> None:
        """Reject insecure configuration at startup without disclosing keys."""
        keys = [key.strip() for key in (
            self.dev_user_api_key, self.dev_reviewer_api_key,
        ) if key.strip()]
        if self.app_env != "development" and (self.enable_dev_endpoints or keys):
            raise RuntimeError(
                "Development endpoints and API keys must be disabled outside development"
            )
        if self.development_access_enabled:
            if any(len(key) < 16 for key in keys):
                raise RuntimeError("Development API keys must contain at least 16 characters")
            if len(set(keys)) != len(keys):
                raise RuntimeError("Development API keys must be distinct")

    def validate_observability_configuration(self) -> None:
        """Validate explicit HTTP base URLs without making network calls."""
        if not math.isfinite(self.jaeger_query_timeout_seconds) or self.jaeger_query_timeout_seconds <= 0:
            raise RuntimeError("JAEGER_QUERY_TIMEOUT_SECONDS must be finite and positive")
        endpoints = [("JAEGER_QUERY_URL", self.jaeger_query_url)]
        if self.otel_otlp_endpoint:
            endpoints.append(("OTEL_OTLP_ENDPOINT", self.otel_otlp_endpoint))
        for name, value in endpoints:
            try:
                parsed = urlsplit(value)
                valid = (
                    value == value.strip()
                    and not any(char.isspace() for char in value)
                    and parsed.scheme in {"http", "https"}
                    and bool(parsed.hostname)
                    and parsed.username is None
                    and parsed.password is None
                    and not parsed.query
                    and not parsed.fragment
                    and (parsed.port is None or parsed.port > 0)
                    and not parsed.path.rstrip("/").endswith(("/api/traces", "/v1/traces"))
                )
            except ValueError:
                valid = False
            if not valid:
                raise RuntimeError(f"{name} must be an HTTP(S) base URL without credentials or trace API suffix")

    def validate_runtime_credentials(self) -> None:
        """Reject incomplete runtime configuration without revealing values.

        Called during application startup, not during import, so offline
        unit tests and administrative tools can load settings independently.
        """
        missing = []
        if not self.mongodb_uri.strip():
            missing.append("MONGODB_URI must be configured")
        if not self.groq_api_key.strip():
            missing.append("GROQ_API_KEY must be configured")
        if len(self.jwt_secret_key.strip()) < 32:
            missing.append("JWT_SECRET_KEY must contain at least 32 characters")
        if missing:
            raise RuntimeError("Invalid runtime credentials: " + "; ".join(missing))


@lru_cache
def get_settings() -> Settings:
    return Settings()
