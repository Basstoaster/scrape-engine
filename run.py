#!/usr/bin/env python3
"""scrape-engine CLI entry point."""

import asyncio
import importlib.util
import sys
from pathlib import Path

import typer
from rich.console import Console

app = typer.Typer(
    name="scrape-engine",
    help="Professional web scraping toolkit. Run jobs or create new ones.",
    add_completion=False,
)
console = Console(stderr=True)


@app.command()
def ihsa(
    output: str = typer.Option("./output", "--output", "-o", help="Output directory"),
    concurrency: int = typer.Option(5, "--concurrency", "-c", help="Parallel fetches"),
    rate_limit: float = typer.Option(2.0, "--rate-limit", "-r", help="Requests per second"),
    limit: int = typer.Option(None, "--limit", "-n", help="Scrape only first N schools"),
    resume: bool = typer.Option(False, "--resume", help="Resume from checkpoint"),
    fresh: bool = typer.Option(False, "--fresh", help="Ignore checkpoint, start fresh"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Discover URLs only"),
    format: str = typer.Option("all", "--format", "-f", help="Output format: csv, json, sqlite, all"),
    save_raw: bool = typer.Option(True, "--save-raw/--no-raw", help="Save raw API responses"),
):
    """Scrape the IHSA school directory."""
    from scrape_engine.jobs.ihsa_schools import run_ihsa_job

    asyncio.run(run_ihsa_job(
        output_dir=output,
        concurrency=concurrency,
        rate_limit=rate_limit,
        limit=limit,
        resume=resume,
        fresh=fresh,
        dry_run=dry_run,
        save_raw=save_raw,
    ))


@app.command()
def custom(
    job: str = typer.Option(..., "--job", "-j", help="Path to job .py file"),
    output: str = typer.Option("./output", "--output", "-o", help="Output directory"),
    concurrency: int = typer.Option(5, "--concurrency", "-c", help="Parallel fetches"),
    rate_limit: float = typer.Option(2.0, "--rate-limit", "-r", help="Requests per second"),
    limit: int = typer.Option(None, "--limit", "-n", help="Max pages to scrape"),
    resume: bool = typer.Option(False, "--resume", help="Resume from checkpoint"),
    fresh: bool = typer.Option(False, "--fresh", help="Ignore checkpoint"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Discover URLs only"),
):
    """Run a custom scraping job from a Python file."""
    from scrape_engine.core.pipeline import Pipeline

    job_path = Path(job)
    if not job_path.exists():
        console.print(f"[red]Job file not found: {job}[/red]")
        raise typer.Exit(1)

    # Load the job module
    spec = importlib.util.spec_from_file_location("custom_job", job_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    if not hasattr(module, "config"):
        console.print("[red]Job file must define a 'config' PipelineConfig object[/red]")
        raise typer.Exit(1)

    config = module.config
    config.output_dir = output
    config.concurrency = concurrency
    config.rate_limit = rate_limit

    pipeline = Pipeline(config)
    asyncio.run(pipeline.run(
        resume=resume,
        fresh=fresh,
        limit=limit,
        dry_run=dry_run,
    ))


if __name__ == "__main__":
    app()
