from document_fixture import make_record
from app.schemas.contract import (
    ERROR_MESSAGES, GENERIC_ERROR, PROCESSING_NOTICE, DocumentView, withheld_notice,
)
from app.services.document_processor import classify_error

KNOWN_MESSAGES = (
    "Document appears to be scanned and needs OCR", "No text could be extracted from the document",
    "All content was withheld by the document guardrail", "PDF is password-protected",
    "Could not decode text file",
)


def test_the_view_hides_internal_fields():
    view = DocumentView.from_record(make_record(status="ready", chunk_count=3, page_count=2))
    dumped = view.model_dump()
    assert "owner_id" not in dumped and "updated_at" not in dumped
    assert (view.status, view.chunk_count, view.error_message, view.notice) == ("ready", 3, None, None)


def test_every_error_code_has_a_fixed_message():
    produced = {classify_error(ValueError(m)) for m in KNOWN_MESSAGES}
    produced |= {"processing_error", "storage_error", "index_not_ready", "server_restarted"}
    assert produced <= set(ERROR_MESSAGES) and len(set(ERROR_MESSAGES.values())) == len(ERROR_MESSAGES)


def test_unknown_error_codes_get_a_generic_message():
    failed = DocumentView.from_record(make_record(status="failed", error_code="something_new"))
    assert (failed.status, failed.error_code, failed.error_message) == ("failed", "something_new", GENERIC_ERROR)
    ready = DocumentView.from_record(make_record(status="ready", error_code="stale"))
    assert (ready.error_code, ready.error_message) == (None, None)


def test_notices():
    for status in ("uploaded", "processing"):
        assert DocumentView.from_record(make_record(status=status)).notice == PROCESSING_NOTICE
    withheld = DocumentView.from_record(make_record(status="ready", withheld_count=2))
    assert withheld.notice == withheld_notice(2) and "2 passage(s)" in withheld.notice
    assert DocumentView.from_record(make_record(status="failed", error_code="no_text")).notice is None