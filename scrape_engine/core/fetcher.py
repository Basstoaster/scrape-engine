"""HTTP session manager with retry, backoff, rotating User-Agent, and robots.txt."""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
from rich.console import Console

from scrape_engine.core.rate_limiter import DomainRateLimiter

console = Console(stderr=True)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36 Edg/123.0.0.0",
    "Mozilla/5.0 (X11; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (X11; Ubuntu; Linux x86_64; rv:125.0) Gecko/20100101 Firefox/125.0",
]


@dataclass
class FetchResult:
    url: str
    status_code: int
    html: str
    elapsed_ms: float
    headers: dict[str, str] = field(default_factory=dict)
    error: str | None = None


@dataclass
class FetcherConfig:
    max_retries: int = 5
    backoff_base: float = 1.0
    backoff_max: float = 60.0
    timeout: float = 30.0
    max_redirects: int = 5
    pool_size: int = 20
    proxy: str | None = None
    respect_robots: bool = True
    rate_limit: float = 2.0
    burst: int = 5


class Fetcher:
    """Async HTTP fetcher with retry, backoff, UA rotation, and robots.txt."""

    def __init__(self, config: FetcherConfig | None = None):
        self.config = config or FetcherConfig()
        self._rate_limiter = DomainRateLimiter(
            rate=self.config.rate_limit, burst=self.config.burst
        )
        self._robots_cache: dict[str, RobotFileParser | None] = {}
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.config.timeout),
                follow_redirects=True,
                max_redirects=self.config.max_redirects,
                limits=httpx.Limits(
                    max_connections=self.config.pool_size,
                    max_keepalive_connections=self.config.pool_size // 2,
                ),
                proxy=self.config.proxy,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    def _random_ua(self) -> str:
        return random.choice(USER_AGENTS)

    async def _check_robots(self, url: str) -> bool:
        if not self.config.respect_robots:
            return True
        parsed = urlparse(url)
        domain = f"{parsed.scheme}://{parsed.netloc}"
        if domain not in self._robots_cache:
            robots_url = f"{domain}/robots.txt"
            try:
                client = await self._get_client()
                resp = await client.get(
                    robots_url,
                    headers={"User-Agent": self._random_ua()},
                )
                rp = RobotFileParser()
                rp.parse(resp.text.splitlines())
                self._robots_cache[domain] = rp
            except Exception:
                self._robots_cache[domain] = None
        rp = self._robots_cache[domain]
        if rp is None:
            return True
        return rp.can_fetch("*", url)

    async def fetch(self, url: str) -> FetchResult:
        """Fetch a URL with retry, backoff, and rate limiting."""
        if not await self._check_robots(url):
            console.log(f"[yellow]Blocked by robots.txt: {url}[/yellow]")
            return FetchResult(
                url=url, status_code=0, html="", elapsed_ms=0,
                error="Blocked by robots.txt",
            )

        await self._rate_limiter.acquire(url)
        client = await self._get_client()

        last_error: str | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                start = time.monotonic()
                resp = await client.get(
                    url, headers={"User-Agent": self._random_ua()}
                )
                elapsed_ms = (time.monotonic() - start) * 1000

                if resp.status_code == 200:
                    return FetchResult(
                        url=url,
                        status_code=200,
                        html=resp.text,
                        elapsed_ms=elapsed_ms,
                        headers=dict(resp.headers),
                    )

                if resp.status_code == 429:
                    retry_after = resp.headers.get("Retry-After")
                    wait = float(retry_after) if retry_after else 30.0
                    console.log(
                        f"[yellow]429 rate limited on {url}, "
                        f"waiting {wait:.0f}s[/yellow]"
                    )
                    await asyncio.sleep(wait)
                    continue

                if resp.status_code >= 500:
                    last_error = f"HTTP {resp.status_code}"
                    console.log(
                        f"[yellow]{last_error} on {url}, "
                        f"retry {attempt + 1}/{self.config.max_retries}[/yellow]"
                    )
                else:
                    # 403, 404, etc. — don't retry
                    console.log(
                        f"[red]HTTP {resp.status_code} on {url}, skipping[/red]"
                    )
                    return FetchResult(
                        url=url,
                        status_code=resp.status_code,
                        html=resp.text,
                        elapsed_ms=elapsed_ms,
                        headers=dict(resp.headers),
                        error=f"HTTP {resp.status_code}",
                    )

            except (httpx.TimeoutException, httpx.ConnectError, httpx.ReadError) as e:
                last_error = f"{type(e).__name__}: {e}"
                console.log(
                    f"[yellow]{last_error} on {url}, "
                    f"retry {attempt + 1}/{self.config.max_retries}[/yellow]"
                )

            if attempt < self.config.max_retries:
                backoff = min(
                    self.config.backoff_max,
                    self.config.backoff_base * (2 ** attempt),
                )
                jitter = random.uniform(0, backoff * 0.5)
                await asyncio.sleep(backoff + jitter)

        console.log(f"[red]Failed after {self.config.max_retries} retries: {url}[/red]")
        return FetchResult(
            url=url, status_code=0, html="", elapsed_ms=0,
            error=last_error or "Max retries exceeded",
        )

    def fetch_sync(self, url: str) -> FetchResult:
        """Synchronous fetch (convenience wrapper)."""
        return asyncio.run(self.fetch(url))

    async def fetch_many(
        self, urls: list[str], concurrency: int = 5
    ) -> list[FetchResult]:
        """Fetch multiple URLs with bounded concurrency."""
        semaphore = asyncio.Semaphore(concurrency)

        async def _fetch_with_sem(url: str) -> FetchResult:
            async with semaphore:
                return await self.fetch(url)

        return await asyncio.gather(*[_fetch_with_sem(u) for u in urls])
