
"""Asynchronous, cache-aware token rate limiting."""

from __future__ import annotations

import asyncio
import math
import time

from collections import deque
from collections.abc import Awaitable, Callable


class RequestTooLarge(Exception):
    """A request exceeds the configured token limit."""


class RateLimitWaitExceeded(TimeoutError):
    """Rate-limit admission exceeded its waiting budget."""


class TokenRateLimiter:
    """Process-local sliding-window token limiter.

    Features:
    - Conservative pre-request token reservations.
    - Provider-reported usage reconciliation.
    - Cache-aware token accounting.
    - Shared provider cooldown.
    - Optional admission timeout.
    - Cancellation-safe asynchronous waiting.

    All operations must execute within one event loop.
    """

    def __init__(
        self,
        limit: int,
        *,
        window: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[
            [float],
            Awaitable[None],
        ] = asyncio.sleep,
    ) -> None:

        if (
            isinstance(limit, bool)
            or not isinstance(limit, int)
            or limit < 0
        ):
            raise ValueError(
                "Token limit must be a non-negative integer"
            )

        if (
            not math.isfinite(window)
            or window <= 0
        ):
            raise ValueError(
                "Rate-limit window must be positive"
            )

        self.limit = limit
        self.window = window

        self._clock = clock
        self._sleep = sleep

        self._events: deque[list[float]] = deque()

        self._lock = asyncio.Lock()
        self._admission_lock = asyncio.Lock()
        self._changed = asyncio.Event()

        self._cooldown_until = 0.0

    def _notify(self) -> None:
        """Notify waiting callers of capacity changes."""

        previous = self._changed

        self._changed = asyncio.Event()

        previous.set()

    def _prune(
        self,
        now: float,
    ) -> None:
        """Discard expired token reservations."""

        while (
            self._events
            and now - self._events[0][0] >= self.window
        ):
            self._events.popleft()

    def used(self) -> int:
        """Return tokens reserved within the current window."""

        if self.limit == 0:
            return 0

        self._prune(
            self._clock()
        )

        return int(
            sum(
                event[1]
                for event in self._events
            )
        )

    @property
    def available_tokens(self) -> int | None:
        """Return current local token availability."""

        if self.limit == 0:
            return None

        return max(
            0,
            self.limit - self.used(),
        )

    @property
    def cooldown_remaining(self) -> float:
        """Return remaining provider cooldown."""

        return max(
            0.0,
            self._cooldown_until - self._clock(),
        )

    def _validate_reservation(
        self,
        tokens: int,
    ) -> None:

        if (
            isinstance(tokens, bool)
            or not isinstance(tokens, int)
            or tokens <= 0
        ):
            raise ValueError(
                "Token reservation must be a positive integer"
            )

        if (
            self.limit > 0
            and tokens > self.limit
        ):
            raise RequestTooLarge(
                f"Request requires approximately {tokens} "
                f"tokens; configured limit is {self.limit}"
            )

    def _capacity_wait(
        self,
        tokens: int,
        now: float,
    ) -> float:
        """Estimate delay until sufficient tokens expire."""

        if self.limit == 0:
            return 0.0

        occupied = sum(
            event[1]
            for event in self._events
        )

        excess = (
            occupied
            + tokens
            - self.limit
        )

        if excess <= 0:
            return 0.0

        released = 0.0

        for timestamp, amount in self._events:

            released += amount

            if released >= excess:

                return max(
                    0.0,
                    timestamp
                    + self.window
                    - now,
                )

        return self.window

    def estimate_wait(
        self,
        tokens: int,
    ) -> float:
        """Return estimated admission delay.

        This is a snapshot, not a token reservation.
        Concurrent requests can change the estimate.
        """

        self._validate_reservation(tokens)

        now = self._clock()

        self._prune(now)

        capacity_wait = self._capacity_wait(
            tokens,
            now,
        )

        cooldown_wait = max(
            0.0,
            self._cooldown_until - now,
        )

        return max(
            capacity_wait,
            cooldown_wait,
        )

    async def _wait_for_change(
        self,
        event: asyncio.Event,
        delay: float,
    ) -> None:
        """Wait for time expiry or updated token capacity."""

        sleeper = asyncio.ensure_future(
            self._sleep(
                max(delay, 0.001)
            )
        )

        notifier = asyncio.create_task(
            event.wait()
        )

        tasks = (
            sleeper,
            notifier,
        )

        try:

            completed, _ = await asyncio.wait(
                tasks,
                return_when=asyncio.FIRST_COMPLETED,
            )

            for task in completed:
                task.result()

        finally:

            for task in tasks:

                if not task.done():
                    task.cancel()

            await asyncio.gather(
                *tasks,
                return_exceptions=True,
            )

    async def acquire(
        self,
        tokens: int,
        *,
        max_wait_seconds: float | None = None,
    ) -> list[float]:
        """Reserve tokens in FIFO order, with a deadline covering queue time.

        The admission lock serializes waiting callers, not provider calls.
        Reconciliation and cooldown updates remain able to wake the head.
        Cancellation releases the admission lock automatically.
        """
        self._validate_reservation(tokens)
        if max_wait_seconds is not None and (
            not math.isfinite(max_wait_seconds) or max_wait_seconds < 0
        ):
            raise ValueError("Maximum waiting time must be finite and non-negative")

        if max_wait_seconds is None:
            async with self._admission_lock:
                return await self._acquire_first(tokens)

        # A zero budget permits immediate admission only. The asyncio timeout
        # also prevents bypassing a queued waiter during lock handover.
        if max_wait_seconds == 0:
            if self._admission_lock.locked() or self.estimate_wait(tokens) > 0:
                raise RateLimitWaitExceeded("Token admission deadline exceeded")
            timeout = asyncio.timeout(0)
            try:
                async with timeout:
                    async with self._admission_lock:
                        if self.estimate_wait(tokens) > 0:
                            raise RateLimitWaitExceeded("Token admission deadline exceeded")
                        return await self._acquire_first(tokens)
            except TimeoutError:
                if timeout.expired():
                    raise RateLimitWaitExceeded("Token admission deadline exceeded") from None
                raise

        started = self._clock()
        timeout = asyncio.timeout(max_wait_seconds)
        try:
            async with timeout:
                async with self._admission_lock:
                    remaining = max_wait_seconds - (self._clock() - started)
                    if remaining <= 0:
                        raise RateLimitWaitExceeded("Token admission deadline exceeded")
                    return await self._acquire_first(tokens, max_wait_seconds=remaining)
        except TimeoutError:
            if timeout.expired():
                raise RateLimitWaitExceeded("Token admission deadline exceeded") from None
            raise

    async def _acquire_first(
        self,
        tokens: int,
        *,
        max_wait_seconds: float | None = None,
    ) -> list[float]:
        """Reserve tokens before submitting a provider request.

        If max_wait_seconds is supplied, admission must
        complete within that time budget.

        Waiting callers do not hold the reservation lock.
        """

        self._validate_reservation(tokens)

        if max_wait_seconds is not None:

            if (
                not math.isfinite(max_wait_seconds)
                or max_wait_seconds < 0
            ):
                raise ValueError(
                    "Maximum waiting time must be "
                    "finite and non-negative"
                )

        started = self._clock()

        deadline = (
            started + max_wait_seconds
            if max_wait_seconds is not None
            else None
        )

        while True:

            async with self._lock:

                now = self._clock()

                self._prune(now)

                if (
                    deadline is not None
                    and now > deadline
                ):
                    raise RateLimitWaitExceeded(
                        "Token admission deadline exceeded"
                    )

                capacity_wait = self._capacity_wait(
                    tokens,
                    now,
                )

                cooldown_wait = max(
                    0.0,
                    self._cooldown_until - now,
                )

                delay = max(
                    capacity_wait,
                    cooldown_wait,
                )

                if delay <= 0:

                    if self.limit == 0:
                        return [0.0, 0.0]

                    ticket = [
                        now,
                        float(tokens),
                    ]

                    self._events.append(
                        ticket
                    )

                    return ticket

                if deadline is not None:

                    remaining = deadline - now

                    if remaining <= 0:

                        raise RateLimitWaitExceeded(
                            "Token admission deadline exceeded"
                        )

                    # Capacity may be reconciled before
                    # the estimated expiry time.
                    delay = min(
                        delay,
                        remaining,
                    )

                changed = self._changed

            await self._wait_for_change(
                changed,
                delay,
            )

    def reconcile(
        self,
        ticket: list[float],
        actual_tokens: int,
        *,
        cached_tokens: int = 0,
    ) -> None:
        """Reconcile provider-reported token usage.

        Only provider-confirmed cached tokens are excluded
        from local rate-limit accounting.

        Request-level usage accounting is handled separately.
        """

        if (
            isinstance(actual_tokens, bool)
            or not isinstance(actual_tokens, int)
            or actual_tokens < 0
        ):
            raise ValueError(
                "Actual usage must be a non-negative integer"
            )

        if (
            isinstance(cached_tokens, bool)
            or not isinstance(cached_tokens, int)
            or cached_tokens < 0
            or cached_tokens > actual_tokens
        ):
            raise ValueError(
                "Invalid cached-token count"
            )

        if self.limit == 0:
            return

        chargeable_tokens = (
            actual_tokens
            - cached_tokens
        )

        previous = ticket[1]

        ticket[1] = float(
            chargeable_tokens
        )

        if previous != ticket[1]:
            self._notify()

    def defer(
        self,
        seconds: float,
    ) -> None:
        """Apply a provider-specified shared cooldown."""

        if (
            not math.isfinite(seconds)
            or seconds < 0
        ):
            raise ValueError(
                "Cooldown must be finite and non-negative"
            )

        deadline = (
            self._clock()
            + seconds
        )

        if deadline > self._cooldown_until:

            self._cooldown_until = deadline

            self._notify()
