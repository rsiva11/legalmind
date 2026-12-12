
"""Persistent workflow jobs and atomic analysis admission."""

from __future__ import annotations

import logging

from pymongo.errors import DuplicateKeyError

from app.config import get_settings
from app.database.mongodb import get_database


logger = logging.getLogger(__name__)


ACTIVE_STATUSES = frozenset({
    "queued",
    "running",
})

MAX_ADMISSION_ATTEMPTS = 3


def _col():

    return get_database()[
        get_settings().jobs_collection
    ]


def _storage_document(
    job_id: str,
    doc: dict,
) -> dict:
    """Build a MongoDB storage representation."""

    body = {
        key: value
        for key, value in doc.items()
        if key != "job_id"
    }

    body["_id"] = job_id

    # Release the unique active identity when a job
    # reaches any terminal state.
    if (
        body.get("status") not in ACTIVE_STATUSES
        or not body.get("active_dedupe_key")
    ):

        body.pop(
            "active_dedupe_key",
            None,
        )

    return body


class MongoJobStore:
    """Persist workflow jobs without exposing raw results."""

    async def save(
        self,
        job_id: str,
        doc: dict,
    ) -> None:
        """Persist a job and release terminal identities."""

        body = _storage_document(
            job_id,
            doc,
        )

        await _col().replace_one(
            {"_id": job_id},
            body,
            upsert=True,
        )

    async def create_or_get_active(
        self,
        job_id: str,
        doc: dict,
    ) -> tuple[str, bool]:
        """Atomically create or join an equivalent active job.

        Returns:
            (job_id, True) when a new job was created.
            (job_id, False) when an active job already exists.

        The unique partial index is the concurrency authority.
        """

        body = _storage_document(
            job_id,
            doc,
        )

        dedupe_key = body.get(
            "active_dedupe_key"
        )

        if (
            not dedupe_key
            or body.get("status") != "queued"
            or body.get("workflow") != "full_analysis"
            or not body.get("initiator_id")
            or not body.get("document_id")
        ):

            raise ValueError(
                "Invalid active analysis admission"
            )

        collection = _col()

        for _ in range(
            MAX_ADMISSION_ATTEMPTS
        ):

            try:

                await collection.insert_one(
                    dict(body)
                )

                return job_id, True

            except DuplicateKeyError:

                existing = await collection.find_one(
                    {
                        "active_dedupe_key": dedupe_key,
                        "workflow": "full_analysis",
                        "initiator_id": (
                            body["initiator_id"]
                        ),
                        "document_id": (
                            body["document_id"]
                        ),
                        "status": {
                            "$in": [
                                "queued",
                                "running",
                            ],
                        },
                    },
                    {
                        "_id": 1,
                    },
                )

                if existing is not None:

                    return (
                        str(existing["_id"]),
                        False,
                    )

                # The conflicting job may have finished
                # between insertion and lookup.
                # Retry admission rather than returning
                # an unknown or unauthorized job ID.

        raise RuntimeError(
            "Could not establish active analysis admission"
        )

    async def get(
        self,
        job_id: str,
    ) -> dict | None:
        """Retrieve a persisted job."""

        doc = await _col().find_one(
            {"_id": job_id}
        )

        if doc is None:
            return None

        doc["job_id"] = doc.pop(
            "_id"
        )

        return doc

    async def fail_orphans(
        self,
        finished_at: str,
    ) -> int:
        """Recover interrupted jobs and release identities."""

        result = await _col().update_many(
            {
                "status": {
                    "$in": [
                        "queued",
                        "running",
                    ],
                },
            },
            {
                "$set": {
                    "status": "failed",
                    "failed_step": "server_restarted",
                    "finished_at": finished_at,
                },
                "$unset": {
                    "active_dedupe_key": "",
                },
            },
        )

        return result.modified_count
