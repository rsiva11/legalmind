"""Request-wide token budgets and task-local agent accounting."""

from __future__ import annotations

import logging

from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Iterator

from app.config import get_settings


logger = logging.getLogger(__name__)


class TokenBudgetExceeded(Exception):
    """The request has insufficient remaining token budget."""


@dataclass
class UsageTracker:
    budget: int

    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    reserved_tokens: int = 0

    uncertain_tokens: int = 0
    unknown_usage_calls: int = 0

    @property
    def total_tokens(self) -> int:
        """Provider-reported token usage only."""

        return (
            self.prompt_tokens
            + self.completion_tokens
        )

    @property
    def remaining_tokens(self) -> int:

        return max(
            0,
            self.budget
            - self.total_tokens
            - self.reserved_tokens
            - self.uncertain_tokens,
        )


_current: ContextVar[UsageTracker | None] = ContextVar(
    "usage_tracker",
    default=None,
)

_agent_current: ContextVar[
    UsageTracker | None
] = ContextVar(
    "agent_usage_tracker",
    default=None,
)


def start_tracking(
    budget: int | None = None,
) -> UsageTracker:

    resolved = (
        get_settings().request_token_budget
        if budget is None
        else budget
    )

    if (
        isinstance(resolved, bool)
        or not isinstance(resolved, int)
        or resolved <= 0
    ):
        raise ValueError(
            "Token budget must be a positive integer"
        )

    tracker = UsageTracker(
        budget=resolved,
    )

    _current.set(tracker)

    return tracker


def get_tracker() -> UsageTracker | None:
    return _current.get()


def start_agent_tracking() -> tuple[
    UsageTracker,
    Token,
]:

    tracker = UsageTracker(
        budget=0,
    )

    token = _agent_current.set(
        tracker
    )

    return tracker, token


def stop_agent_tracking(
    token: Token,
) -> None:

    _agent_current.reset(token)


def _trackers() -> Iterator[UsageTracker]:

    seen: set[int] = set()

    for tracker in (
        _current.get(),
        _agent_current.get(),
    ):
        if tracker is None:
            continue

        identity = id(tracker)

        if identity in seen:
            continue

        seen.add(identity)

        yield tracker


def _validate_nonnegative(
    value: int,
    name: str,
) -> None:

    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or value < 0
    ):
        raise ValueError(
            f"{name} must be a non-negative integer"
        )


def record_usage(
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
) -> None:

    _validate_nonnegative(
        prompt_tokens,
        "Prompt tokens",
    )

    _validate_nonnegative(
        completion_tokens,
        "Completion tokens",
    )

    _validate_nonnegative(
        latency_ms,
        "Latency",
    )

    for tracker in _trackers():

        tracker.calls += 1

        tracker.prompt_tokens += (
            prompt_tokens
        )

        tracker.completion_tokens += (
            completion_tokens
        )

        tracker.latency_ms += latency_ms


def record_unknown_usage(
    estimated_tokens: int,
    latency_ms: int,
) -> None:
    """Account conservatively for unreported provider usage."""

    _validate_nonnegative(
        estimated_tokens,
        "Estimated tokens",
    )

    _validate_nonnegative(
        latency_ms,
        "Latency",
    )

    for tracker in _trackers():

        tracker.calls += 1
        tracker.unknown_usage_calls += 1

        tracker.uncertain_tokens += (
            estimated_tokens
        )

        tracker.latency_ms += latency_ms


def ensure_budget() -> None:

    tracker = _current.get()

    if tracker is None:
        return

    if tracker.remaining_tokens <= 0:

        logger.warning(
            "Token budget exhausted: "
            "used=%d reserved=%d uncertain=%d budget=%d",
            tracker.total_tokens,
            tracker.reserved_tokens,
            tracker.uncertain_tokens,
            tracker.budget,
        )

        raise TokenBudgetExceeded(
            "Request token budget exhausted"
        )


@contextmanager
def reserve_budget(
    tokens: int,
) -> Iterator[None]:
    """Reserve estimated usage before asynchronous execution."""

    if (
        isinstance(tokens, bool)
        or not isinstance(tokens, int)
        or tokens <= 0
    ):
        raise ValueError(
            "Token reservation must be a positive integer"
        )

    tracker = _current.get()

    if tracker is None:
        yield
        return

    if tokens > tracker.remaining_tokens:

        logger.warning(
            "Insufficient token budget: "
            "requested=%d remaining=%d",
            tokens,
            tracker.remaining_tokens,
        )

        raise TokenBudgetExceeded(
            "Insufficient remaining request token budget"
        )

    tracker.reserved_tokens += tokens

    try:
        yield

    finally:
        tracker.reserved_tokens -= tokens


def estimate_tokens(
    text: str,
) -> int:
    """Approximate pre-flight token estimate."""

    if not isinstance(text, str):
        raise TypeError(
            "Token estimation requires text"
        )

    return len(text) // 4 + 1
