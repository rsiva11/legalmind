
"""Regression tests for jurisdiction-aware research coordination."""

import asyncio
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.agents.research.agent import ResearchAgent
from app.agents.research.schemas import (
    ResearchInput,
    ResearchResult,
)
from app.guardrails.guardrail_manager import GuardrailManager
from app.guardrails.tool_guardrail import (
    ToolGuardrail,
    ToolPolicy,
    ToolRegistry,
    ToolSpec,
)
from app.knowledge.jurisdiction import (
    jurisdiction_matches,
    jurisdiction_name,
)
from app.knowledge.knowledge_tools import SEARCH_TOOL
from app.orchestration.research_query import (
    MAX_QUERY_CHARS,
    PRIORITY_TOPICS,
    build_research_query,
)
from app.orchestration.workflow import _run_agent
from app.schemas.knowledge import (
    KnowledgeHit,
    SearchKnowledgeOutput,
    SearchKnowledgeParams,
)

from knowledge_fixture import build_kb
from test_workflow import (
    Fake,
    full_deps,
    run,
    start,
)


def make_contract(*topics):
    return SimpleNamespace(
        clauses=[
            SimpleNamespace(clause_type=topic)
            for topic in topics
        ]
    )


@pytest.mark.parametrize(
    "registered",
    [
        "IN",
        "India",
        "INDIA",
        "Republic of India",
        " Indian ",
    ],
)
def test_indian_jurisdiction_aliases(registered):
    assert jurisdiction_matches(
        "IN",
        registered,
    )


def test_foreign_jurisdiction_is_rejected():
    assert not jurisdiction_matches(
        "IN",
        "US",
    )

    assert not jurisdiction_matches(
        "IN",
        "United Kingdom",
    )


def test_unknown_jurisdiction_requires_exact_code():
    assert jurisdiction_matches(
        "SG",
        "SG",
    )

    assert not jurisdiction_matches(
        "SG",
        "Singapore",
    )


def test_unscoped_research_remains_compatible():
    assert jurisdiction_matches(
        None,
        "India",
    )

    assert jurisdiction_matches(
        None,
        "US",
    )


def test_invalid_jurisdiction_is_rejected():
    with pytest.raises(ValidationError):
        ResearchInput(
            question="Contract validity",
            jurisdiction="india",
        )

    with pytest.raises(ValueError):
        jurisdiction_name("INVALID")


def test_query_includes_jurisdiction_and_contract_type():
    query = build_research_query(
        make_contract(
            "termination",
            "payment",
        ),
        jurisdiction="IN",
        contract_type="service_agreement",
    )

    assert "India" in query
    assert "service agreement" in query
    assert "termination" in query
    assert "payment" in query


def test_query_does_not_hardcode_india():
    query = build_research_query(
        make_contract("termination"),
        jurisdiction="SG",
    )

    assert "SG" in query
    assert "India" not in query


def test_unscoped_query_does_not_assume_jurisdiction():
    query = build_research_query(
        make_contract("termination"),
    )

    assert "India" not in query
    assert "Indian" not in query


def test_query_covers_all_supported_clause_topics():
    query = build_research_query(
        make_contract(*PRIORITY_TOPICS),
        jurisdiction="IN",
        contract_type="service_agreement",
    )

    assert len(query) <= MAX_QUERY_CHARS

    for topic in PRIORITY_TOPICS:
        assert topic.replace("_", " ") in query


def test_query_prioritizes_legal_topics():
    query = build_research_query(
        make_contract(
            "payment",
            "termination",
            "governing_law",
        ),
        jurisdiction="IN",
    )

    assert (
        query.index("governing law")
        < query.index("termination")
        < query.index("payment")
    )


def test_query_removes_duplicate_topics():
    query = build_research_query(
        make_contract(
            "termination",
            "termination",
            "payment",
        ),
    )

    assert query.count("termination") == 1


def test_empty_contract_uses_fallback_topics():
    query = build_research_query(
        make_contract(),
        jurisdiction="IN",
    )

    assert "contract validity" in query
    assert "governing law" in query
    assert "dispute resolution" in query


def test_query_exceeding_tool_limit_is_rejected():
    with pytest.raises(ValueError):
        build_research_query(
            make_contract("termination"),
            contract_type="x" * 600,
        )


def make_research_agent(
    tmp_path,
    monkeypatch,
    hits,
):
    manifest, _ = build_kb(
        tmp_path,
        monkeypatch,
        ingest=False,
    )

    template = manifest.sources[0]

    indian_source = template.model_copy(
        update={
            "id": "india-contract-law",
            "jurisdiction": "India",
        }
    )

    foreign_source = template.model_copy(
        update={
            "id": "foreign-contract-law",
            "jurisdiction": "US",
        }
    )

    manifest = manifest.model_copy(
        update={
            "sources": [
                indian_source,
                foreign_source,
            ],
        }
    )

    calls = []

    async def handler(params):
        calls.append(params)

        return SearchKnowledgeOutput(
            hits=hits,
        )

    registry = ToolRegistry()

    registry.register(
        ToolSpec(
            name=SEARCH_TOOL,
            description="Synthetic research search",
            params=SearchKnowledgeParams,
            output=SearchKnowledgeOutput,
            handler=handler,
        )
    )

    guardrails = GuardrailManager(
        tools=ToolGuardrail(
            registry,
            ToolPolicy(
                {"research": {SEARCH_TOOL}}
            ),
        )
    )

    agent = ResearchAgent(
        manifest=manifest,
        guardrails=guardrails,
    )

    return agent, calls


def make_hit(
    source_id,
    *,
    chunk_index=0,
    text="Contractual notice is required.",
    score=0.9,
):
    return KnowledgeHit(
        source_id=source_id,
        chunk_index=chunk_index,
        page_number=1,
        text=text,
        score=score,
    )


def execute_research(agent, jurisdiction):
    result = asyncio.run(
        agent.run(
            ResearchInput(
                question="Contractual notice requirements",
                jurisdiction=jurisdiction,
            )
        )
    )

    assert result.status == "ok", result.error_type

    return result.output


def test_research_excludes_foreign_passages(
    tmp_path,
    monkeypatch,
):
    agent, calls = make_research_agent(
        tmp_path,
        monkeypatch,
        [
            make_hit(
                "foreign-contract-law",
                text="Foreign statutory provision.",
                score=0.99,
            ),
            make_hit(
                "india-contract-law",
                text="Indian statutory provision.",
                score=0.85,
            ),
        ],
    )

    result = execute_research(
        agent,
        "IN",
    )

    assert result.status == "found"
    assert len(calls) == 1
    assert len(result.passages) == 1
    assert result.passages[0].label == "K1"
    assert result.passages[0].source_id == (
        "india-contract-law"
    )

    assert len(result.sources) == 1
    assert result.sources[0].jurisdiction == "India"
    assert result.dropped_count == 1

    assert "Foreign statutory provision." not in (
        result.context
    )


def test_unsupported_jurisdiction_skips_search(
    tmp_path,
    monkeypatch,
):
    agent, calls = make_research_agent(
        tmp_path,
        monkeypatch,
        [],
    )

    result = execute_research(
        agent,
        "SG",
    )

    assert result.status == "unavailable"
    assert result.unavailable_reason == (
        "jurisdiction_not_supported"
    )

    assert result.passages == []
    assert result.sources == []
    assert result.context == ""
    assert calls == []


def test_only_foreign_hits_returns_not_found(
    tmp_path,
    monkeypatch,
):
    agent, _ = make_research_agent(
        tmp_path,
        monkeypatch,
        [
            make_hit(
                "foreign-contract-law",
            ),
        ],
    )

    result = execute_research(
        agent,
        "IN",
    )

    assert result.status == "not_found"
    assert result.passages == []
    assert result.sources == []
    assert result.context == ""
    assert result.dropped_count == 1


def test_duplicate_research_hits_are_removed(
    tmp_path,
    monkeypatch,
):
    hit = make_hit(
        "india-contract-law",
    )

    agent, _ = make_research_agent(
        tmp_path,
        monkeypatch,
        [hit, hit],
    )

    result = execute_research(
        agent,
        "IN",
    )

    assert result.status == "found"
    assert len(result.passages) == 1
    assert len(result.sources) == 1
    assert result.dropped_count == 1


def test_workflow_propagates_research_scope():
    research = Fake(
        "research",
        ResearchResult(status="found"),
    )

    deps = full_deps(
        research=research,
        include_analysis_research=True,
    )

    state = run(
        start(
            document_id="d1",
            mode="full_analysis",
            jurisdiction="IN",
            contract_type="service_agreement",
        ),
        deps,
    )

    assert state.status == "completed"
    assert len(research.inputs) == 1

    request = research.inputs[0]

    assert request.jurisdiction == "IN"
    assert "India" in request.question
    assert "service agreement" in request.question

    assert state.research is not None

    assert [
        step.agent for step in state.steps
    ] == [
        "contract",
        "research",
        "compliance",
        "risk",
        "verification",
        "summary",
    ]


def test_research_exception_does_not_stop_analysis():
    deps = full_deps(
        research=Fake(
            "research",
            boom=True,
        ),
        include_analysis_research=True,
    )

    state = run(
        start(
            document_id="d1",
            mode="full_analysis",
        ),
        deps,
    )

    assert state.status == "completed"
    assert state.research is None

    assert state.compliance is not None
    assert state.risk is not None
    assert state.verification is not None
    assert state.summary is not None

    assert any(
        "research step failed" in warning
        for warning in state.warnings
    )


@pytest.mark.parametrize(
    "research_result, expected_warning",
    [
        (
            ResearchResult(status="unavailable"),
            "Legal reference research was unavailable",
        ),
        (
            ResearchResult(status="not_found"),
            "No relevant registered legal reference",
        ),
        (
            ResearchResult(
                status="found",
                truncated=True,
            ),
            "Legal reference research was limited",
        ),
    ],
)
def test_research_limitations_are_reported(
    research_result,
    expected_warning,
):
    deps = full_deps(
        research=Fake(
            "research",
            research_result,
        ),
        include_analysis_research=True,
    )

    state = run(
        start(
            document_id="d1",
            mode="full_analysis",
        ),
        deps,
    )

    assert state.status == "completed"

    assert any(
        expected_warning in warning
        for warning in state.warnings
    )

    assert state.summary.status == "ok_with_gaps"

    assert any(
        expected_warning in warning
        for warning in state.summary.could_not_confirm
    )


@pytest.mark.parametrize(
    "fatal, expected_status",
    [
        (False, "running"),
        (True, "failed"),
    ],
)
def test_single_agent_exception_respects_fatal_flag(
    fatal,
    expected_status,
):
    state = start(
        document_id="d1",
        mode="full_analysis",
    )

    agent = Fake(
        "research",
        boom=True,
    )

    output = asyncio.run(
        _run_agent(
            state,
            agent,
            lambda: ResearchInput(
                question="Contract validity"
            ),
            fatal=fatal,
        )
    )

    assert output is None
    assert state.status == expected_status
    assert len(state.steps) == 1

    step = state.steps[0]

    assert step.agent == "research"
    assert step.status == "failed"
    assert step.error_type == "RuntimeError"
    assert step.duration_ms >= 0

    if fatal:
        assert state.failed_step == "research"
    else:
        assert state.failed_step is None
        assert len(state.warnings) == 1
