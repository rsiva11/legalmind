"""Schemas for development-only diagnostic operations."""

from typing import Literal

from pydantic import BaseModel


SyntheticWorkflow = Literal[
    "full_analysis",
    "legal_question",
]


class SeededJob(BaseModel):
    """Result of creating a synthetic flagged job."""

    job_id: str

    review_id: str

    workflow: str

    note: str