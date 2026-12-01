from app.business_logic.escalation_rules import MESSAGES
from app.human_review.review_rules import HIGH_PRIORITY_CODES, allowed_decisions, priority_for


def test_urgent_codes_are_high_priority():
    for code in HIGH_PRIORITY_CODES:
        assert priority_for([code]) == "high", code


def test_other_codes_are_normal_priority():
    normal = [c for c in MESSAGES if c not in HIGH_PRIORITY_CODES]
    assert normal and all(priority_for([c]) == "normal" for c in normal)
    assert priority_for([]) == "normal"


def test_the_highest_code_wins():
    assert priority_for(["items_withheld", "many_unresolved_rules", "verification_failed"]) == "high"


def test_priority_codes_are_real_escalation_codes():
    assert HIGH_PRIORITY_CODES <= set(MESSAGES)


def test_analysis_reports_can_be_modified():
    assert allowed_decisions("full_analysis") == {"approve", "reject", "modify"}


def test_model_written_answers_can_only_be_approved_or_rejected():
    assert allowed_decisions("legal_question") == {"approve", "reject"}
    assert allowed_decisions("document_qa") == {"approve", "reject"}