"""Token-bucket rate limiter with per-domain support."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from urllib.parse import urlparse


class TokenBucket:
    """Token-bucket rate limiter."""

    def __init__(self, rate: float = 2.0, burst: int = 5):
        self.rate = rate
        self.burst = burst
        self.tokens = float(burst)
        self.last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self.last_refill
        self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
        self.last_refill = now

    async def acquire(self) -> None:
        """Wait until a token is available, then consume one."""
        while True:
            async with self._lock:
                self._refill()
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
            await asyncio.sleep(1.0 / self.rate)

    def acquire_sync(self) -> None:
        """Blocking version for sync code."""
        while True:
            self._refill()
            if self.tokens >= 1.0:
                self.tokens -= 1.0
                return
            time.sleep(1.0 / self.rate)


class DomainRateLimiter:
    """Per-domain rate limiting."""

    def __init__(self, rate: float = 2.0, burst: int = 5):
        self.rate = rate
        self.burst = burst
        self._buckets: dict[str, TokenBucket] = defaultdict(
            lambda: TokenBucket(self.rate, self.burst)
        )

    def _domain(self, url: str) -> str:
        return urlparse(url).netloc

    async def acquire(self, url: str) -> None:
        bucket = self._buckets[self._domain(url)]
        await bucket.acquire()

    def acquire_sync(self, url: str) -> None:
        bucket = self._buckets[self._domain(url)]
        bucket.acquire_sync()
