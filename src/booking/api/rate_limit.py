"""Request rate limits per source: protection from guessing and from flooding.

The simplest form the course asks for in LR 4B: a sliding window of request
times per key, kept in process memory. Limits therefore apply per process;
with several instances the effective limit multiplies. LR 7 moves the counters
to a shared cache.
"""

import asyncio
import math
import time
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

# Default limits; STRIDE "denial of service" in docs/architecture/overview.md.
TOKEN_ISSUE_LIMIT = (5, 60)  # sign-in: 5 attempts a minute per source
BOOKING_CREATE_LIMIT = (30, 60)  # booking requests: 30 a minute per source


class RateLimited(HTTPException):
    """429 with Retry-After in whole seconds (RFC 9110, 10.2.3)."""

    def __init__(self, retry_after: float) -> None:
        seconds = max(1, math.ceil(retry_after))
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests, retry later",
            headers={"Retry-After": str(seconds)},
        )
        self.retry_after = seconds


class RateLimiter:
    """Sliding window: at most `limit` hits per key in the last `window_seconds`."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._longest_window = 0.0
        self._lock = asyncio.Lock()

    async def check(self, key: str, *, limit: int, window_seconds: float) -> None:
        """Count a hit for `key`, or raise `RateLimited` if the window is full.

        A rejected request is not counted: a client that waits `Retry-After`
        seconds gets through.
        """
        async with self._lock:
            now = self._clock()
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - window_seconds:
                hits.popleft()
            if len(hits) >= limit:
                raise RateLimited(retry_after=hits[0] + window_seconds - now)
            hits.append(now)
            self._longest_window = max(self._longest_window, window_seconds)
            self._forget_idle(now)

    def _forget_idle(self, now: float) -> None:
        """Keys with no hits inside any window are dropped: memory stays bounded."""
        cutoff = now - self._longest_window
        idle = [key for key, hits in self._hits.items() if not hits or hits[-1] <= cutoff]
        for key in idle:
            del self._hits[key]


def get_rate_limiter(request: Request) -> RateLimiter:
    """One limiter per application, created in `create_app`."""
    limiter: RateLimiter = request.app.state.rate_limiter
    return limiter


def rate_limit(name: str, limit: int, window_seconds: float) -> Callable[..., Awaitable[None]]:
    """FastAPI dependency: `dependencies=[Depends(rate_limit("auth:token", 5, 60))]`.

    The key is the operation name plus the client address.
    """

    async def dependency(
        request: Request,
        limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    ) -> None:
        source = request.client.host if request.client else "unknown"
        await limiter.check(f"{name}:{source}", limit=limit, window_seconds=window_seconds)

    return dependency
