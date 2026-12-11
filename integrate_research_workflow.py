
"""Integrate jurisdiction-aware research into the LegalMind workflow."""

import ast
import os
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent

TARGET = (
    ROOT
    / "backend"
    / "app"
    / "orchestration"
    / "workflow.py"
)


def replace_once(
    source: str,
    old: str,
    new: str,
) -> str:
    count = source.count(old)

    if count != 1:
        raise RuntimeError(
            f"Expected exactly one source match; found {count}. "
            "No changes have been written."
        )

    return source.replace(old, new, 1)


def migrate() -> None:
    original = TARGET.read_text(
        encoding="utf-8"
    )

    if (
        "from app.orchestration.research_query "
        "import build_research_query"
    ) in original:
        raise RuntimeError(
            "Research workflow integration already exists "
            "or has been partially applied. Inspect workflow.py."
        )

    updated = original

    updated = replace_once(
        updated,
        "from app.orchestration.state import WorkflowState",
        (
            "from app.orchestration.state import WorkflowState\n"
            "from app.orchestration.research_query "
            "import build_research_query"
        ),
    )

    updated = replace_once(
        updated,
        (
            "lambda: ResearchInput("
            "question=_build_research_query(contract)),"
        ),
        (
            "lambda: ResearchInput(\n"
            "                question=build_research_query(\n"
            "                    contract,\n"
            "                    jurisdiction=state.jurisdiction,\n"
            "                    contract_type=state.contract_type,\n"
            "                ),\n"
            "                jurisdiction=state.jurisdiction,\n"
            "            ),"
        ),
    )

    updated = replace_once(
        updated,
        '''def _build_research_query(contract: Any) -> str:
    topics = sorted({c.clause_type.replace("_", " ") for c in contract.clauses})
    if not topics:
        return "contract validity, termination notice, governing law, and dispute resolution under Indian law"
    return "Indian statutory rules on " + ", ".join(topics[:6])''',
        '''def _build_research_query(
    contract: Any,
    *,
    jurisdiction: str | None = None,
    contract_type: str | None = None,
) -> str:
    """Backward-compatible research query entry point."""
    return build_research_query(
        contract,
        jurisdiction=jurisdiction,
        contract_type=contract_type,
    )''',
    )

    updated = replace_once(
        updated,
        '''        if research.status == "unavailable":
            state.warnings.append(
                "Legal reference research was unavailable; the report is based on the uploaded document and configured checks."
            )''',
        '''        if research.status == "unavailable":
            state.warnings.append(
                "Legal reference research was unavailable; "
                "the report is based on the uploaded document "
                "and configured checks."
            )
        elif research.status == "not_found":
            state.warnings.append(
                "No relevant registered legal reference passages "
                "were retrieved. The report relies on document "
                "evidence and configured checks."
            )

        if research.truncated:
            state.warnings.append(
                "Legal reference research was limited by the "
                "configured context budget."
            )''',
    )

    updated = replace_once(
        updated,
        '''    try:
        result = await agent.run(build_input())
    except Exception as exc:  # BaseAgent.run never raises, so this is a bug or a bad input
        logger.error("Workflow step %s raised %s", agent.name, type(exc).__name__)
        state.record_error(agent.name, type(exc).__name__)
        return None
    state.record_step(result, fatal=fatal)
    return result.output if result.status == "ok" else None''',
        '''    started = time.perf_counter()

    try:
        result = await agent.run(build_input())
    except Exception as exc:
        logger.error(
            "Workflow step %s raised %s",
            agent.name,
            type(exc).__name__,
        )

        result = AgentResult(
            agent=agent.name,
            status="failed",
            output=None,
            error_type=type(exc).__name__,
            duration_ms=int(
                (time.perf_counter() - started) * 1000
            ),
            usage=AgentUsage(),
        )

    state.record_step(result, fatal=fatal)

    return result.output if result.status == "ok" else None''',
    )

    # Validate the complete resulting Python module.
    ast.parse(updated, filename=str(TARGET))
    compile(updated, str(TARGET), "exec")

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".tmp",
            dir=TARGET.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(updated)

        os.replace(temporary_path, TARGET)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    print("SUCCESS: Research workflow integration applied.")
    print(f"Updated: {TARGET}")
    print("Syntax validation: PASSED")


if __name__ == "__main__":
    migrate()
