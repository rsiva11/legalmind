
"""Request-wide token budgeting and task-local agent accounting."""

import logging
from contextlib import contextmanager
from contextvars import ContextVar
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

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def remaining_tokens(self) -> int:
        return max(
            0,
            self.budget
            - self.total_tokens
            - self.reserved_tokens,
        )


_current: ContextVar[UsageTracker | None] = ContextVar(
    "usage_tracker",
    default=None,
)

_agent_current: ContextVar[UsageTracker | None] = ContextVar(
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

    if resolved <= 0:
        raise ValueError("Token budget must be positive")

    tracker = UsageTracker(budget=resolved)
    _current.set(tracker)

    return tracker


def get_tracker() -> UsageTracker | None:
    return _current.get()


def start_agent_tracking() -> tuple[UsageTracker, object]:
    tracker = UsageTracker(budget=0)
    token = _agent_current.set(tracker)

    return tracker, token


def stop_agent_tracking(token: object) -> None:
    _agent_current.reset(token)


def record_usage(
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
) -> None:
    for tracker in (
        _current.get(),
        _agent_current.get(),
    ):
        if tracker is None:
            continue

        tracker.calls += 1
        tracker.prompt_tokens += prompt_tokens
        tracker.completion_tokens += completion_tokens
        tracker.latency_ms += latency_ms


def ensure_budget() -> None:
    tracker = _current.get()

    if tracker is not None and tracker.remaining_tokens <= 0:
        logger.warning(
            "Token budget exhausted: used=%d reserved=%d budget=%d",
            tracker.total_tokens,
            tracker.reserved_tokens,
            tracker.budget,
        )

        raise TokenBudgetExceeded(
            f"Token budget of {tracker.budget} exceeded"
        )


@contextmanager
def reserve_budget(tokens: int) -> Iterator[None]:
    """Reserve estimated tokens before an asynchronous LLM call.

    Reservation and release contain no await points, making
    them atomic within the request's asyncio event loop.
    """

    if isinstance(tokens, bool) or not isinstance(tokens, int):
        raise ValueError("Token reservation must be an integer")

    if tokens <= 0:
        raise ValueError("Token reservation must be positive")

    tracker = _current.get()

    if tracker is None:
        yield
        return

    if tokens > tracker.remaining_tokens:
        logger.warning(
            "Insufficient token budget: requested=%d remaining=%d",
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


def estimate_tokens(text: str) -> int:
    """Approximate token count for pre-flight budgeting."""

    return len(text) // 4 + 1
