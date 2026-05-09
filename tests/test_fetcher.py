"""Tests for fetcher and rate limiter."""

import asyncio
import time

import pytest

from scrape_engine.core.fetcher import Fetcher, FetcherConfig, FetchResult
from scrape_engine.core.rate_limiter import DomainRateLimiter, TokenBucket


class TestTokenBucket:
    def test_initial_burst(self):
        bucket = TokenBucket(rate=2.0, burst=3)
        # Should be able to acquire burst tokens immediately
        for _ in range(3):
            bucket.acquire_sync()
        # Tokens should be depleted now — next call would block

    def test_rate_refill(self):
        bucket = TokenBucket(rate=10.0, burst=1)
        bucket.acquire_sync()
        # After consuming, wait for refill
        time.sleep(0.15)
        bucket.acquire_sync()  # Should succeed after refill


class TestDomainRateLimiter:
    def test_per_domain_isolation(self):
        limiter = DomainRateLimiter(rate=100.0, burst=5)
        # Different domains should have separate buckets
        asyncio.run(limiter.acquire("https://example.com/a"))
        asyncio.run(limiter.acquire("https://other.com/b"))
        assert len(limiter._buckets) == 2


class TestFetcher:
    @pytest.mark.asyncio
    async def test_fetch_success(self):
        fetcher = Fetcher(FetcherConfig(respect_robots=False, rate_limit=10.0))
        try:
            result = await fetcher.fetch("https://httpbin.org/get")
            assert result.status_code == 200
            assert len(result.html) > 0
            assert result.elapsed_ms > 0
            assert result.error is None
        finally:
            await fetcher.close()

    @pytest.mark.asyncio
    async def test_fetch_404(self):
        fetcher = Fetcher(FetcherConfig(respect_robots=False, rate_limit=10.0))
        try:
            result = await fetcher.fetch("https://httpbin.org/status/404")
            assert result.status_code == 404
            assert result.error is not None
        finally:
            await fetcher.close()

    @pytest.mark.asyncio
    async def test_fetch_result_dataclass(self):
        result = FetchResult(
            url="https://example.com",
            status_code=200,
            html="<html></html>",
            elapsed_ms=100.0,
        )
        assert result.url == "https://example.com"
        assert result.error is None

    @pytest.mark.asyncio
    async def test_fetch_many(self):
        fetcher = Fetcher(FetcherConfig(respect_robots=False, rate_limit=10.0))
        try:
            urls = [
                "https://httpbin.org/get",
                "https://httpbin.org/headers",
            ]
            results = await fetcher.fetch_many(urls, concurrency=2)
            assert len(results) == 2
            assert all(r.status_code == 200 for r in results)
        finally:
            await fetcher.close()
