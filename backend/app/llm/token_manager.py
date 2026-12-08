import logging
from contextvars import ContextVar
from dataclasses import dataclass

from app.config import get_settings

logger = logging.getLogger(__name__)


class TokenBudgetExceeded(Exception):
    """The current request has used up its token budget."""


@dataclass
class UsageTracker:
    budget: int
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


_current: ContextVar[UsageTracker | None] = ContextVar("usage_tracker", default=None)
_agent_current: ContextVar[UsageTracker | None] = ContextVar("agent_usage_tracker", default=None)


def start_tracking(budget: int | None = None) -> UsageTracker:
    """Begin tracking for the current request. Call once, at the start of a request."""
    tracker = UsageTracker(budget=budget or get_settings().request_token_budget)
    _current.set(tracker)
    return tracker


def get_tracker() -> UsageTracker | None:
    """Return the request-wide tracker used for enforcing the token budget."""
    return _current.get()


def start_agent_tracking() -> tuple[UsageTracker, object]:
    """Start task-local usage accounting for one agent execution.

    The request tracker remains shared for budget enforcement; this separate
    ContextVar prevents concurrently running agents from attributing each
    other's token usage to their own metrics.
    """
    tracker = UsageTracker(budget=0)
    token = _agent_current.set(tracker)
    return tracker, token


def stop_agent_tracking(token: object) -> None:
    _agent_current.reset(token)


def record_usage(prompt_tokens: int, completion_tokens: int, latency_ms: int) -> None:
    request_tracker = _current.get()
    if request_tracker is not None:
        request_tracker.calls += 1
        request_tracker.prompt_tokens += prompt_tokens
        request_tracker.completion_tokens += completion_tokens
        request_tracker.latency_ms += latency_ms

    agent_tracker = _agent_current.get()
    if agent_tracker is not None:
        agent_tracker.calls += 1
        agent_tracker.prompt_tokens += prompt_tokens
        agent_tracker.completion_tokens += completion_tokens
        agent_tracker.latency_ms += latency_ms


def ensure_budget() -> None:
    """Raise before an LLM call if the request already used its budget."""
    tracker = _current.get()
    if tracker and tracker.total_tokens >= tracker.budget:
        logger.warning("Token budget exceeded: %d/%d", tracker.total_tokens, tracker.budget)
        raise TokenBudgetExceeded(f"Token budget of {tracker.budget} exceeded")


def estimate_tokens(text: str) -> int:
    """Rough estimate (about 4 characters per token) for pre-flight size checks."""
    return len(text) // 4 + 1