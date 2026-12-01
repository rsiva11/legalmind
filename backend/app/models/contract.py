from datetime import datetime
from typing import Literal

from pydantic import BaseModel

DocState = Literal["uploaded", "processing", "ready", "failed"]


class DocumentRecord(BaseModel):
    """The stored record of an uploaded document. Never returned to a caller directly."""

    document_id: str
    owner_id: str
    original_filename: str
    extension: str
    size_bytes: int
    sha256: str
    status: DocState = "uploaded"
    error_code: str | None = None
    page_count: int | None = None
    chunk_count: int | None = None
    withheld_count: int = 0  # passages withheld by the document guardrail at upload
    needs_review: bool = False
    created_at: datetime
    updated_at: datetime
    processed_at: datetime | None = None