"""Validated UTC analytics windows for bounded historical queries."""

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, Query


def get_date_window(
    start: datetime | None = Query(None),
    end: datetime | None = Query(None),
) -> tuple[datetime, datetime] | None:
    if start is None and end is None:
        return None
    if (
        start is None or end is None
        or start.utcoffset() is None or end.utcoffset() is None
    ):
        raise HTTPException(422, "Provide timezone-aware start and end timestamps.")
    start = start.astimezone(timezone.utc)
    end = end.astimezone(timezone.utc)
    if start >= end or end - start > timedelta(days=60):
        raise HTTPException(422, "The time window must be positive and at most 60 days.")
    return start, end


def date_window_query(field: str, window: tuple[datetime, datetime]) -> dict:
    """Support existing ISO-string and BSON datetime storage without migration."""
    converted = {"$convert": {"input": "$" + field, "to": "date", "onError": None, "onNull": None}}
    start, end = window
    return {"$expr": {"$and": [
        {"$gte": [converted, start]},
        {"$lt": [converted, end]},
    ]}}
