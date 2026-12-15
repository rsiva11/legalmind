from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models.contract import DocState, DocumentRecord

ERROR_MESSAGES = {
    "needs_ocr": "This looks like a scanned document. Scanned files are not supported yet; upload a text-based PDF.",
    "no_text": "No readable text could be extracted from this file.",
    "all_withheld": "All of the content was withheld by a safety check, so nothing could be analysed.",
    "password_protected": "This PDF is password-protected. Remove the password and upload it again.",
    "unreadable_text": "The text file could not be decoded.",
    "processing_error": "The file could not be processed.",
    "storage_error": "The document could not be stored. Please try again.",
    "index_not_ready": "The document was processed, but the search index did not become ready in time. Please upload it again.",
    "server_restarted": "The server restarted while this document was being processed. Please upload it again.",
}
GENERIC_ERROR = ERROR_MESSAGES["processing_error"]
PROCESSING_NOTICE = "Your document is being processed. This can take a minute."


def withheld_notice(count: int) -> str:
    return (
        f"{count} passage(s) were withheld as suspicious and will not be used. "
        "Results for this document will be held for human review."
    )


class DocumentView(BaseModel):
    """What a user sees about a document. The owner and internal timestamps are left out."""

    document_id: str
    original_filename: str
    extension: str
    size_bytes: int
    sha256: str
    status: DocState
    error_code: str | None = None
    error_message: str | None = None
    page_count: int | None = None
    chunk_count: int | None = None
    withheld_count: int = 0
    needs_review: bool = False
    notice: str | None = None
    created_at: datetime
    processed_at: datetime | None = None

    @classmethod
    def from_record(cls, r: DocumentRecord) -> "DocumentView":
        notice = None
        if r.status in ("uploaded", "processing"):
            notice = PROCESSING_NOTICE
        elif r.status == "ready" and r.withheld_count > 0:
            notice = withheld_notice(r.withheld_count)
        message = ERROR_MESSAGES.get(r.error_code or "", GENERIC_ERROR) if r.status == "failed" else None
        return cls(
            document_id=r.document_id, original_filename=r.original_filename, extension=r.extension,
            size_bytes=r.size_bytes, sha256=r.sha256, status=r.status,
            error_code=r.error_code if r.status == "failed" else None, error_message=message,
            page_count=r.page_count, chunk_count=r.chunk_count, withheld_count=r.withheld_count,
            needs_review=r.needs_review, notice=notice, created_at=r.created_at, processed_at=r.processed_at,
        )

class ContractAnalysisRequest(BaseModel):
    """Required rule scope for full analysis of a contract in the URL."""

    model_config = ConfigDict(extra="forbid")

    jurisdiction: str = Field(
        pattern=r"^[A-Z]{2}$",
        description="Two-letter uppercase jurisdiction code, for example IN",
    )
    contract_type: str = Field(
        pattern=r"^[a-z][a-z0-9_]{1,63}$",
        description="Governed contract type, for example service_agreement",
    )
