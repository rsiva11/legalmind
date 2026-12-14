
"""Authorized contract analysis and duplicate prevention."""

from __future__ import annotations

import hashlib
import json
import logging

from app.core.security import Actor
from app.human_review.release import ReleasedResult
from app.models.contract import DocumentRecord
from app.orchestration.orchestrator import (
    Orchestrator,
    Submission,
)
from app.orchestration.router import RoutingError
from app.orchestration.state import WorkflowRequest
from app.services.document_service import DocumentService


logger = logging.getLogger(__name__)


DOCUMENT_MODES = frozenset({
    "document_qa",
    "full_analysis",
})


# Increment if the deduplication identity format changes.
ACTIVE_IDENTITY_VERSION = "legalmind-active-analysis-v1"


def _build_active_dedupe_key(
    *,
    request: WorkflowRequest,
    actor: Actor,
    document: DocumentRecord,
) -> str:
    """Build a stable, document-revision-aware identity.

    Only equivalent requests from the same authenticated
    actor and against the same document revision can
    share an active workflow.

    The raw identity payload is never persisted or logged.
    """

    if request.mode != "full_analysis":

        raise ValueError(
            "Deduplication requires full analysis"
        )

    if request.document_id != document.document_id:

        raise ValueError(
            "Analysis document identity mismatch"
        )

    if document.status != "ready":

        raise ValueError(
            "Document must be ready for analysis"
        )

    payload = {
        "identity_version": (
            ACTIVE_IDENTITY_VERSION
        ),
        "actor_id": actor.actor_id,
        "actor_role": actor.role,
        "document_owner_id": document.owner_id,
        "document_id": document.document_id,
        "document_sha256": document.sha256,
        "document_updated_at": (
            document.updated_at.isoformat()
        ),
        "document_processed_at": (
            document.processed_at.isoformat()
            if document.processed_at is not None
            else None
        ),
        "document_withheld_count": (
            document.withheld_count
        ),
        "document_chunk_count": (
            document.chunk_count
        ),
        "document_needs_review": (
            document.needs_review
        ),
        "request": request.model_dump(
            mode="json"
        ),
    }

    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest()


class AnalysisService:
    """Coordinate authorized document-analysis workflows."""

    def __init__(
        self,
        orchestrator: Orchestrator,
        documents: DocumentService | None = None,
    ) -> None:

        self._orchestrator = orchestrator

        self._documents = documents

    async def submit(
        self,
        *,
        request: WorkflowRequest,
        actor: Actor,
    ) -> Submission:
        """Validate readiness and prevent duplicate active jobs."""

        if request.mode == "full_analysis" and (
            not request.jurisdiction or not request.contract_type
        ):
            raise RoutingError(
                "Jurisdiction and contract type are required for full analysis"
            )

        withheld_count = 0

        active_dedupe_key: str | None = None

        if (
            request.document_id is not None
            and request.mode in DOCUMENT_MODES
        ):

            if self._documents is None:

                raise RuntimeError(
                    "Document service is not configured"
                )

            # Ownership and readiness are validated
            # before any deduplication identity is built.
            record = (
                await self._documents.require_ready(
                    request.document_id,
                    actor,
                )
            )

            withheld_count = (
                record.withheld_count
            )

            if request.mode == "full_analysis":

                active_dedupe_key = (
                    _build_active_dedupe_key(
                        request=request,
                        actor=actor,
                        document=record,
                    )
                )

        if active_dedupe_key is not None:

            return await self._orchestrator.submit(
                request,
                document_withheld_count=withheld_count,
                initiator_id=actor.actor_id,
                active_dedupe_key=active_dedupe_key,
            )

        # General legal questions and document Q&A
        # retain their existing submission behavior.
        return await self._orchestrator.submit(
            request,
            document_withheld_count=withheld_count,
            initiator_id=actor.actor_id,
        )

    async def get_result(
        self,
        *,
        job_id: str,
        actor: Actor,
    ) -> ReleasedResult | None:
        """Retrieve an authorized, release-safe result."""

        return await self._orchestrator.get_authorized_result(
            job_id,
            actor,
        )
