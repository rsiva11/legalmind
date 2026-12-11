
"""Align workflow test fixtures with verified evaluation."""

import ast
import os
import tempfile
from pathlib import Path


TARGET = (
    Path(__file__).resolve().parent
    / "tests"
    / "backend"
    / "unit"
    / "test_workflow.py"
)


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError(
            "Unexpected fixture source. "
            "No changes written."
        )

    return source.replace(old, new, 1)


def migrate():
    original = TARGET.read_text(
        encoding="utf-8"
    )

    updated = replace_once(
        original,
        "CTX = make_context()",
        '''def workflow_analysis():
    return good_analysis().model_copy(
        update={"document_id": "d1"},
        deep=True,
    )


def workflow_compliance(analysis):
    return comp_report(analysis).model_copy(
        update={"document_id": analysis.document_id},
        deep=True,
    )


def workflow_risk(analysis):
    return risk_report(analysis).model_copy(
        update={"document_id": analysis.document_id},
        deep=True,
    )


def workflow_context():
    context = make_context()

    return context.model_copy(
        update={
            "evidence": [
                item.model_copy(
                    update={"document_id": "d1"},
                    deep=True,
                )
                for item in context.evidence
            ]
        },
        deep=True,
    )


CTX = workflow_context()'''
    )

    updated = replace_once(
        updated,
        "from app.agents.base_agent import AgentResult, AgentUsage",
        '''from app.agents.base_agent import AgentResult, AgentUsage
from app.agents.verification.agent import build_claims
from app.agents.verification.schemas import ItemVerification'''
    )

    updated = replace_once(
        updated,
        '''def verification_report(result="pass"):
    return VerificationReport(
        document_id="d1", result=result, items=[], withheld_item_ids=[], withheld_finding_ids=[],
        issues=[], semantic_checked=True, counts={},
    )''',
        '''def verification_report(result="pass"):
    analysis = workflow_analysis()

    claims = build_claims(
        analysis,
        [],
    )

    verdict = (
        "unclear"
        if result == "fail"
        else "verified"
    )

    items = [
        ItemVerification(
            item_id=claim.item_id,
            kind=claim.kind,
            label=claim.label,
            verdict=verdict,
            reasons=(
                ["Synthetic verification failure"]
                if verdict == "unclear"
                else []
            ),
        )
        for claim in claims
    ]

    return VerificationReport(
        document_id=analysis.document_id,
        result=result,
        items=items,
        withheld_item_ids=[
            item.item_id
            for item in items
            if item.verdict != "verified"
        ],
        withheld_finding_ids=[],
        issues=[],
        semantic_checked=True,
        counts={verdict: len(items)},
    )'''
    )

    replacements = {
        "a = good_analysis()":
            "a = workflow_analysis()",

        'Fake("compliance", comp_report(a),':
            'Fake("compliance", workflow_compliance(a),',

        'Fake("risk", risk_report(a),':
            'Fake("risk", workflow_risk(a),',


    }

    for old, new in replacements.items():
        if old not in updated:
            raise RuntimeError(
                f"Expected fixture expression missing: {old}"
            )

        updated = updated.replace(old, new)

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

    print("SUCCESS: Workflow fixtures corrected.")
    print(f"Updated: {TARGET}")
    print("Syntax validation: PASSED")
    print("Production code unchanged.")


if __name__ == "__main__":
    migrate()
