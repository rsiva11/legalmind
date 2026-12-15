"""Dedicated machine-to-machine Prometheus authorization; never a user JWT."""
from __future__ import annotations

import re
import secrets
from pathlib import Path

from fastapi import HTTPException, Request

from app.config import get_settings


def read_scrape_token(filename: str) -> str:
    """Read a bounded high-entropy hex token without leaking file contents."""
    with Path(filename).open("r", encoding="ascii") as stream:
        token = stream.read(129).strip()
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        raise ValueError("Invalid scraper credential format")
    return token


def require_scrape_token(request: Request) -> None:
    """Reject unauthenticated scrapes regardless of source IP or proxy headers."""
    filename = get_settings().metrics_scrape_token_file
    headers = {"Cache-Control": "no-store"}
    if not filename:
        raise HTTPException(404, "Not found", headers=headers)
    try:
        expected = read_scrape_token(filename)
    except (OSError, ValueError):
        raise HTTPException(503, "Scrape authorization unavailable", headers=headers) from None

    values = request.headers.getlist("authorization")
    provided = values[0].split() if len(values) == 1 else []
    if (
        len(provided) != 2
        or provided[0].lower() != "bearer"
        or not re.fullmatch(r"[a-f0-9]{64}", provided[1])
        or not secrets.compare_digest(provided[1], expected)
    ):
        raise HTTPException(
            401, "Missing or invalid scraper credentials",
            headers={**headers, "WWW-Authenticate": "Bearer"},
        )
