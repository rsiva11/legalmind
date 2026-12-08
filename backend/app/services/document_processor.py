import asyncio
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi.concurrency import run_in_threadpool

from app.config import get_settings
from app.ingestion.ingestion_pipeline import ingest_document
from app.knowledge import vector_store
from app.utils.time_utils import utc_now

from app.observability.tracing import trace_async_span

logger = logging.getLogger(__name__)

# Matched against the fixed messages raised by our own ingestion code, never against library text
_KNOWN = (
    ("needs OCR", "needs_ocr"),
    ("No text could be extracted", "no_text"),
    ("All content was withheld", "all_withheld"),
    ("password-protected", "password_protected"),
    ("Could not decode text file", "unreadable_text"),
)


def classify_error(exc: Exception) -> str:
    if isinstance(exc, ValueError):
        message = str(exc)
        for needle, code in _KNOWN:
            if needle in message:
                return code
    return "processing_error"


def stored_path(document_id: str, extension: str) -> Path:
    return Path(get_settings().upload_dir) / f"{document_id}{extension}"


class ProcessingFailure(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _default_embed() -> Callable[[list[str]], list[list[float]]]:
    from app.knowledge.embedding_service import embed_documents  # loads the model library

    return embed_documents


class DocumentProcessor:
    """Runs ingestion for uploaded documents in the background. It never raises and never stores error text."""

    def __init__(
        self,
        store: Any,
        vectors: Any = None,
        *,
        ingest_fn: Callable | None = None,
        embed_fn: Callable | None = None,
        max_concurrent: int | None = None,
        ready_timeout: float | None = None,
        poll_interval: float | None = None,
    ) -> None:
        settings = get_settings()
        self._store = store
        self._vectors = vectors if vectors is not None else vector_store
        self._ingest = ingest_fn or ingest_document
        self._embed = embed_fn
        self._sem = asyncio.Semaphore(max_concurrent or settings.max_concurrent_ingestions)
        self._ready_timeout = settings.document_ready_timeout_seconds if ready_timeout is None else ready_timeout
        self._poll = settings.document_ready_poll_seconds if poll_interval is None else poll_interval
        self._tasks: set[asyncio.Task] = set()

    def start(self, document_id: str) -> None:
        task = asyncio.create_task(self.process(document_id), name=f"doc-{document_id}")
        self._tasks.add(task)  # a strong reference, so the task is not garbage collected
        task.add_done_callback(self._tasks.discard)

    async def process(self, document_id: str) -> None:
        async with trace_async_span(
            "document.process",
            attributes={"document.id": document_id},
        ):
            async with self._sem:  # waiting here is "uploaded"
                try:
                    doc = await self._store.get(document_id)
                except Exception as exc:
                    logger.error(
                        "Could not load document %s: %s",
                        document_id,
                        type(exc).__name__,
                    )
                    return

                if doc is None or doc.get("status") != "uploaded":
                    return

                await self._update(document_id, status="processing")

                try:
                    await self._run(document_id, doc)

                except ProcessingFailure as failure:
                    await self._fail(document_id, failure.code)

                except asyncio.CancelledError:
                    await self._fail(document_id, "server_restarted")
                    raise

                except Exception as exc:
                    code = classify_error(exc)
                    logger.error(
                        "Document processing failed id=%s code=%s (%s)",
                        document_id,
                        code,
                        type(exc).__name__,
                    )
                    await self._fail(document_id, code)

    async def _run(self, document_id: str, doc: dict) -> None:
        path = stored_path(document_id, doc["extension"])
        result = await run_in_threadpool(self._ingest, path)  # parsing is slow: keep it off the event loop
        embed = self._embed or await run_in_threadpool(_default_embed)
        vectors = await run_in_threadpool(embed, [c.text for c in result.chunks])
        try:
            await self._vectors.delete_document(document_id)  # clears older chunks, so re-processing is safe
            await self._vectors.add_chunks(document_id, result.chunks, vectors)
        except Exception as exc:
            logger.error("Storing chunks failed id=%s: %s", document_id, type(exc).__name__)
            await self._cleanup(document_id)
            raise ProcessingFailure("storage_error") from None
        if not await self._wait_searchable(document_id, vectors[0]):
            await self._cleanup(document_id)
            raise ProcessingFailure("index_not_ready")
        await self._update(
            document_id, status="ready", error_code=None, page_count=result.page_count,
            chunk_count=len(result.chunks), withheld_count=result.withheld_count,
            needs_review=result.needs_review, processed_at=utc_now().isoformat(),
        )

    async def _wait_searchable(self, document_id: str, probe: list[float]) -> bool:
        """Atlas indexes new chunks a few seconds after insert. Wait until a search finds them."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self._ready_timeout
        while True:
            try:
                if await self._vectors.search(probe, document_id, 1):
                    return True
            except Exception as exc:
                logger.error("Index probe failed id=%s: %s", document_id, type(exc).__name__)
                raise ProcessingFailure("storage_error") from None
            if loop.time() >= deadline:
                return False
            await asyncio.sleep(self._poll)

    async def _cleanup(self, document_id: str) -> None:
        try:
            await self._vectors.delete_document(document_id)
        except Exception as exc:
            logger.error("Chunk cleanup failed id=%s: %s", document_id, type(exc).__name__)

    async def _update(self, document_id: str, **fields) -> None:
        fields["updated_at"] = utc_now().isoformat()
        try:
            await self._store.update(document_id, fields)
        except Exception as exc:  # recover_orphans cleans up at the next start
            logger.error("Could not update document %s: %s", document_id, type(exc).__name__)

    async def _fail(self, document_id: str, code: str) -> None:
        await self._update(document_id, status="failed", error_code=code, processed_at=utc_now().isoformat())

    async def recover_orphans(self) -> int:
        count = await self._store.fail_orphans(utc_now().isoformat())
        if count:
            logger.warning("Marked %d unfinished documents from a previous run as failed", count)
        return count

    async def wait_all(self) -> None:
        await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def shutdown(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)