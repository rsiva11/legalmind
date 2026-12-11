
"""Integrate verified recomputation into the analysis workflow."""

import ast
import os
import tempfile
from pathlib import Path


TARGET = (
    Path(__file__).resolve().parent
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
    if source.count(old) != 1:
        raise RuntimeError(
            "Unexpected workflow source. "
            "No changes written."
        )

    return source.replace(
        old,
        new,
        1,
    )


def migrate() -> None:
    original = TARGET.read_text(
        encoding="utf-8"
    )

    import_line = (
        "from app.orchestration.verified_evaluation "
        "import apply_verified_evaluation"
    )

    if import_line in original:
        raise RuntimeError(
            "Verified evaluation integration "
            "already exists."
        )

    updated = replace_once(
        original,
        "from app.orchestration.state import WorkflowState",
        (
            "from app.orchestration.state "
            "import WorkflowState\n"
            + import_line
        ),
    )

    updated = replace_once(
        updated,
        (
            "    state.verification = verification\n"
            "\n"
            "    summary = await _run_agent("
        ),
        (
            "    state.verification = verification\n"
            "\n"
            "    if not apply_verified_evaluation(\n"
            "        state,\n"
            "        compliance_rules=compliance_rules,\n"
            "        risk_rules=risk_rules,\n"
            "    ):\n"
            "        return\n"
            "\n"
            "    verification = state.verification\n"
            "\n"
            "    summary = await _run_agent("
        ),
    )

    ast.parse(
        updated,
        filename=str(TARGET),
    )

    compile(
        updated,
        str(TARGET),
        "exec",
    )

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            suffix=".tmp",
            dir=TARGET.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(
                temporary.name
            )

            temporary.write(updated)

        os.replace(
            temporary_path,
            TARGET,
        )

    finally:
        if temporary_path is not None:
            temporary_path.unlink(
                missing_ok=True
            )

    print(
        "SUCCESS: Verified evaluation "
        "integration applied."
    )

    print(f"Updated: {TARGET}")
    print("Syntax validation: PASSED")


if __name__ == "__main__":
    migrate()
