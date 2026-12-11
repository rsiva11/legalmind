"""Asynchronous token rate limiting with provider cooldown."""

from __future__ import annotations

import asyncio
import math
import time

from collections import deque
from collections.abc import Awaitable, Callable


class RequestTooLarge(Exception):
    """A single request exceeds the configured token limit."""


class TokenRateLimiter:
    """Process-local sliding-window token limiter.

    Reservations are synchronized within one asyncio event loop.
    Waiting callers never hold the reservation lock.
    """

    def __init__(
        self,
        limit: int,
        *,
        window: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[
            [float], Awaitable[None]
        ] = asyncio.sleep,
    ) -> None:

        if isinstance(limit, bool) or not isinstance(limit, int):
            raise ValueError(
                "Token limit must be an integer"
            )

        if limit < 0:
            raise ValueError(
                "Token limit cannot be negative"
            )

        if not math.isfinite(window) or window <= 0:
            raise ValueError(
                "Rate-limit window must be positive"
            )

        self.limit = limit
        self.window = window

        self._clock = clock
        self._sleep = sleep

        self._events: deque[list[float]] = deque()

        self._lock = asyncio.Lock()
        self._changed = asyncio.Event()

        self._cooldown_until = 0.0

    def _notify(self) -> None:
        """Wake callers waiting for updated capacity."""

        previous = self._changed
        self._changed = asyncio.Event()
        previous.set()

    def _prune(self, now: float) -> None:
        while (
            self._events
            and now - self._events[0][0] >= self.window
        ):
            self._events.popleft()

    def used(self) -> int:
        """Return tokens reserved inside the current window."""

        if self.limit == 0:
            return 0

        self._prune(
            self._clock()
        )

        return int(sum(
            event[1]
            for event in self._events
        ))

    def _capacity_wait(
        self,
        tokens: int,
        now: float,
    ) -> float:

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
                    timestamp + self.window - now,
                )

        return self.window

    async def _wait_for_change(
        self,
        event: asyncio.Event,
        delay: float,
    ) -> None:

        sleeper = asyncio.ensure_future(
            self._sleep(max(delay, 0.01))
        )

        notifier = asyncio.create_task(
            event.wait()
        )

        tasks = (sleeper, notifier)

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
    ) -> list[float]:
        """Reserve tokens without blocking other waiting callers."""

        if (
            isinstance(tokens, bool)
            or not isinstance(tokens, int)
            or tokens <= 0
        ):
            raise ValueError(
                "Token reservation must be a positive integer"
            )

        if self.limit > 0 and tokens > self.limit:
            raise RequestTooLarge(
                f"Request requires approximately {tokens} "
                f"tokens; configured limit is {self.limit}"
            )

        while True:

            async with self._lock:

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

                    self._events.append(ticket)

                    return ticket

                changed = self._changed

            # Never wait while holding the lock.
            await self._wait_for_change(
                changed,
                delay,
            )

    def reconcile(
        self,
        ticket: list[float],
        actual_tokens: int,
    ) -> None:
        """Update a reservation using provider-reported usage."""

        if (
            isinstance(actual_tokens, bool)
            or not isinstance(actual_tokens, int)
            or actual_tokens < 0
        ):
            raise ValueError(
                "Actual token usage must be a non-negative integer"
            )

        if self.limit == 0:
            return

        ticket[1] = float(actual_tokens)

        self._notify()

    def defer(
        self,
        seconds: float,
    ) -> None:
        """Apply a shared cooldown following provider throttling."""

        if not math.isfinite(seconds) or seconds < 0:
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

    @property
    def cooldown_remaining(self) -> float:

        return max(
            0.0,
            self._cooldown_until - self._clock(),
        )
