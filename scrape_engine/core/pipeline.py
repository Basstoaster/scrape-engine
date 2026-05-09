"""Pipeline: orchestrates discover → fetch → parse → store."""

from __future__ import annotations

import asyncio
import logging
import signal
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)

from scrape_engine.core.fetcher import Fetcher, FetcherConfig, FetchResult
from scrape_engine.core.parser import BaseParser
from scrape_engine.exporters.csv_exporter import CSVExporter
from scrape_engine.exporters.json_exporter import JSONExporter
from scrape_engine.exporters.sqlite_exporter import SQLiteExporter
from scrape_engine.utils.checkpoint import Checkpoint
from scrape_engine.utils.logging_config import setup_logging

console = Console(stderr=True)
logger = logging.getLogger("scrape_engine")


@dataclass
class PipelineConfig:
    name: str
    start_urls: list[str]
    parser: BaseParser
    rate_limit: float = 2.0
    burst: int = 5
    concurrency: int = 5
    max_pages: int | None = None
    output_dir: str = "./output"
    output_formats: list[str] = field(default_factory=lambda: ["csv", "json", "sqlite"])
    checkpoint_every: int = 50
    checkpoint_file: str | None = None
    save_raw_html: bool = False
    log_file: str | None = None
    respect_robots: bool = True
    # Optional hooks for jobs that need custom discovery or post-processing
    discover_fn: Callable | None = None
    post_process_fn: Callable | None = None


@dataclass
class PipelineStats:
    total_urls: int = 0
    success: int = 0
    failed: int = 0
    skipped: int = 0
    elapsed_time: float = 0.0


class Pipeline:
    """Three-phase scrape pipeline: discover → extract → export."""

    def __init__(self, config: PipelineConfig):
        self.config = config
        self.stats = PipelineStats()
        self._interrupted = False

        # Setup output directory
        self.output_dir = Path(config.output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Logging
        log_file = config.log_file or str(self.output_dir / "scrape.log")
        setup_logging(log_file=log_file)

        # Checkpoint
        cp_file = config.checkpoint_file or str(
            self.output_dir / f"{config.name}_checkpoint.json"
        )
        self.checkpoint = Checkpoint(cp_file)

        # Fetcher
        self.fetcher = Fetcher(
            FetcherConfig(
                rate_limit=config.rate_limit,
                burst=config.burst,
                respect_robots=config.respect_robots,
            )
        )

    def _setup_signal_handler(self) -> None:
        def _handler(sig, frame):
            console.print("\n[yellow]Interrupted! Saving checkpoint...[/yellow]")
            self.checkpoint.save()
            self._interrupted = True

        signal.signal(signal.SIGINT, _handler)

    async def run(
        self,
        resume: bool = False,
        fresh: bool = False,
        limit: int | None = None,
        dry_run: bool = False,
    ) -> PipelineStats:
        """Execute the full pipeline."""
        self._setup_signal_handler()
        start_time = time.monotonic()

        try:
            # Phase 0: Handle checkpoint
            if fresh:
                self.checkpoint.clear()
            elif resume and self.checkpoint.exists():
                self.checkpoint.load()
                console.print(
                    f"[green]Resumed from checkpoint: "
                    f"{len(self.checkpoint.completed_urls)} completed, "
                    f"{len(self.checkpoint.pending_urls())} pending[/green]"
                )

            # Phase 1: Discovery
            if not self.checkpoint.discovered_urls:
                console.print("[bold]Phase 1: Discovery[/bold]")
                urls = await self._discover()
                self.checkpoint.discovered_urls = urls
                self.checkpoint.save()
                console.print(f"[green]Discovered {len(urls)} URLs[/green]")
            else:
                urls = self.checkpoint.discovered_urls
                console.print(
                    f"[green]Using {len(urls)} previously discovered URLs[/green]"
                )

            if dry_run:
                console.print("[yellow]Dry run — skipping extraction[/yellow]")
                for u in urls[:20]:
                    console.print(f"  {u}")
                if len(urls) > 20:
                    console.print(f"  ... and {len(urls) - 20} more")
                self.stats.total_urls = len(urls)
                return self.stats

            # Apply limit
            pending = self.checkpoint.pending_urls()
            if limit is not None:
                pending = pending[:limit]

            self.stats.total_urls = len(pending)

            if not pending:
                console.print("[green]No pending URLs to process.[/green]")
                return self.stats

            # Phase 2: Extraction
            console.print(
                f"[bold]Phase 2: Extraction ({len(pending)} URLs)[/bold]"
            )
            records = await self._extract(pending)

            # Phase 3: Export
            if records:
                console.print(
                    f"[bold]Phase 3: Export ({len(records)} records)[/bold]"
                )
                self._export(records)

        finally:
            await self.fetcher.close()

        self.stats.elapsed_time = time.monotonic() - start_time
        self._print_summary()
        return self.stats

    async def _discover(self) -> list[str]:
        """Phase 1: Discover all detail page URLs."""
        if self.config.discover_fn:
            return await self.config.discover_fn(self.fetcher)

        all_urls: list[str] = []
        for start_url in self.config.start_urls:
            result = await self.fetcher.fetch(start_url)
            if result.status_code != 200:
                logger.error(f"Failed to fetch start URL: {start_url}")
                continue
            urls = self.config.parser.parse_list_page(result.html)
            all_urls.extend(urls)
            logger.info(f"Found {len(urls)} URLs from {start_url}")

        # Dedup while preserving order
        seen = set()
        deduped = []
        for u in all_urls:
            if u not in seen:
                seen.add(u)
                deduped.append(u)

        if self.config.max_pages:
            deduped = deduped[: self.config.max_pages]
        return deduped

    async def _extract(self, urls: list[str]) -> list[dict[str, Any]]:
        """Phase 2: Fetch and parse detail pages with progress bar."""
        records: list[dict[str, Any]] = []
        semaphore = asyncio.Semaphore(self.config.concurrency)
        checkpoint_counter = 0

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Scraping", total=len(urls))

            async def _process(url: str) -> dict[str, Any] | None:
                if self._interrupted:
                    return None
                async with semaphore:
                    result = await self.fetcher.fetch(url)

                if result.error:
                    self.stats.failed += 1
                    self.checkpoint.mark_failed(url)
                    progress.advance(task)
                    return None

                try:
                    record = self.config.parser.parse_detail_page(
                        result.html, url
                    )
                    record["_scrape_timestamp"] = time.strftime("%Y-%m-%dT%H:%M:%SZ")
                    record["_source_url"] = url

                    # Save raw HTML if configured
                    if self.config.save_raw_html:
                        raw_dir = self.output_dir / "raw_html"
                        raw_dir.mkdir(parents=True, exist_ok=True)
                        slug = url.rstrip("/").split("/")[-1]
                        raw_path = raw_dir / f"{slug}.html"
                        raw_path.write_text(result.html, encoding="utf-8")
                        record["_raw_html_path"] = str(raw_path)

                    self.stats.success += 1
                    self.checkpoint.mark_completed(url, record)
                    progress.advance(task)
                    return record

                except Exception as e:
                    logger.warning(f"Parse error on {url}: {e}")
                    self.stats.failed += 1
                    self.checkpoint.mark_failed(url)
                    progress.advance(task)
                    return None

            # Process in batches to allow periodic checkpointing
            batch_size = self.config.checkpoint_every
            for i in range(0, len(urls), batch_size):
                if self._interrupted:
                    break
                batch = urls[i : i + batch_size]
                results = await asyncio.gather(*[_process(u) for u in batch])
                batch_records = [r for r in results if r is not None]
                records.extend(batch_records)
                checkpoint_counter += len(batch)
                self.checkpoint.save()
                logger.info(
                    f"Checkpoint saved ({checkpoint_counter}/{len(urls)} processed)"
                )

        return records

    def _export(self, records: list[dict[str, Any]]) -> None:
        """Phase 3: Write records to configured output formats."""
        # If the job has a post-process hook, apply it
        if self.config.post_process_fn:
            self.config.post_process_fn(records, self.output_dir)
            return

        name = self.config.name

        if "csv" in self.config.output_formats:
            path = self.output_dir / f"{name}.csv"
            with CSVExporter(path) as exp:
                exp.write_records(records)
            logger.info(f"Exported CSV: {path}")

        if "json" in self.config.output_formats:
            path = self.output_dir / f"{name}.json"
            with JSONExporter(path) as exp:
                exp.write_records(records)
            logger.info(f"Exported JSON: {path}")

        if "sqlite" in self.config.output_formats:
            path = self.output_dir / f"{name}.db"
            with SQLiteExporter(path, table=name) as exp:
                exp.write_records(records)
            logger.info(f"Exported SQLite: {path}")

    def _print_summary(self) -> None:
        console.print("\n[bold]━━━ Summary ━━━[/bold]")
        console.print(f"  Total URLs:   {self.stats.total_urls}")
        console.print(f"  Success:      {self.stats.success}")
        console.print(f"  Failed:       {self.stats.failed}")
        console.print(f"  Skipped:      {self.stats.skipped}")
        console.print(f"  Elapsed:      {self.stats.elapsed_time:.1f}s")
