"""
IHSA School Directory scraper — reference job for scrape-engine.

Data source: IHSA public API (https://api.ihsa.org/v1/schools)
This is an API-first scrape — no HTML parsing or JS rendering needed.

Phases:
  1. Discovery: GET /v1/schools → list of school IDs
  2. Extraction: For each school, hit 3 API endpoints:
     - /v1/schools/{id}          → school detail
     - /v1/schools/{id}/staff2   → administrators
     - /v1/schools/{id}/staff/{pid}/email → individual emails
     - /v1/schools/{id}/entries  → activities/sports
  3. Export: SQLite (with separate admins table), CSV, JSON
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)

from scrape_engine.core.fetcher import Fetcher, FetcherConfig
from scrape_engine.core.pipeline import PipelineConfig
from scrape_engine.exporters.csv_exporter import CSVExporter
from scrape_engine.exporters.json_exporter import JSONExporter
from scrape_engine.exporters.sqlite_exporter import SQLiteExporter
from scrape_engine.utils.checkpoint import Checkpoint
from scrape_engine.utils.logging_config import setup_logging
from scrape_engine.utils.validators import clean_phone, clean_url, clean_zip

console = Console(stderr=True)
logger = logging.getLogger("scrape_engine")

API_BASE = "https://api.ihsa.org/v1"


@dataclass
class IHSASchool:
    school_id: str
    school_name: str
    formal_name: str
    school_address: str
    city: str
    state: str
    zip_code: str
    phone: str | None
    fax: str | None
    school_website: str | None
    conference: str | None
    division: str | None
    classification: str | None
    enrollment: str | None
    county: str | None
    nickname_boys: str | None
    nickname_girls: str | None
    school_type: str | None
    colors: str | None
    administrators: list[dict] = field(default_factory=list)
    activities: list[str] = field(default_factory=list)
    _scrape_timestamp: str | None = None
    _source_url: str | None = None
    _raw_html_path: str | None = None


async def discover_schools(fetcher: Fetcher) -> list[str]:
    """Phase 1: Get all school IDs from the API."""
    result = await fetcher.fetch(f"{API_BASE}/schools")
    if result.error:
        logger.error(f"Failed to fetch school list: {result.error}")
        return []
    data = json.loads(result.html)
    schools = data.get("data", [])
    school_ids = [s["SchoolID"] for s in schools]
    logger.info(f"Discovered {len(school_ids)} schools")
    return [f"{API_BASE}/schools/{sid}" for sid in school_ids]


async def extract_school(
    fetcher: Fetcher, school_url: str, save_raw: bool = False, output_dir: Path | None = None
) -> dict[str, Any] | None:
    """Phase 2: Extract full data for one school via API endpoints."""
    school_id = school_url.rstrip("/").split("/")[-1]

    # Fetch detail, staff, and entries in parallel
    detail_url = f"{API_BASE}/schools/{school_id}"
    staff_url = f"{API_BASE}/schools/{school_id}/staff2"
    entries_url = f"{API_BASE}/schools/{school_id}/entries"

    detail_r, staff_r, entries_r = await asyncio.gather(
        fetcher.fetch(detail_url),
        fetcher.fetch(staff_url),
        fetcher.fetch(entries_url),
    )

    if detail_r.error:
        logger.warning(f"Failed detail for {school_id}: {detail_r.error}")
        return None

    # Parse detail
    try:
        detail = json.loads(detail_r.html).get("data", {})
    except (json.JSONDecodeError, AttributeError):
        logger.warning(f"Invalid JSON in detail for {school_id}")
        return None

    # Parse conferences
    conferences = detail.get("Conferences", [])
    conference = conferences[0]["ConferenceName"] if conferences else None

    # Parse staff
    administrators = []
    if not staff_r.error:
        try:
            staff_data = json.loads(staff_r.html).get("data", {})
            admin_list = staff_data.get("Administration", [])

            # Fetch emails for staff who have them (with concurrency limit)
            email_tasks = []
            for person in admin_list:
                if person.get("HasEmail"):
                    pid = person["PersonID"]
                    email_tasks.append((person, pid))

            # Batch email fetches
            if email_tasks:
                email_urls = [
                    f"{API_BASE}/schools/{school_id}/staff/{pid}/email"
                    for _, pid in email_tasks
                ]
                email_results = await fetcher.fetch_many(email_urls, concurrency=3)
                email_map = {}
                for (person, pid), result in zip(email_tasks, email_results):
                    if not result.error:
                        try:
                            email_map[pid] = json.loads(result.html).get("email")
                        except (json.JSONDecodeError, AttributeError):
                            pass

            # Build administrator records (dedup by PersonID+RoleID)
            seen = set()
            for person in admin_list:
                key = (person.get("PersonID"), person.get("RoleID"))
                if key in seen:
                    continue
                seen.add(key)
                pid = person.get("PersonID")
                email = email_map.get(pid) if email_tasks else None
                administrators.append({
                    "name": person.get("Name"),
                    "title": person.get("DefaultTitle"),
                    "email": email,
                    "phone": clean_phone(person.get("Phone")),
                    "fax": clean_phone(person.get("Fax")) if person.get("Fax") else None,
                })
        except (json.JSONDecodeError, AttributeError) as e:
            logger.warning(f"Failed staff parse for {school_id}: {e}")

    # Parse activities
    activities = []
    if not entries_r.error:
        try:
            entries = json.loads(entries_r.html).get("data", [])
            activity_names = sorted(set(e["ActivityName"] for e in entries if e.get("ActivityName")))
            activities = activity_names
        except (json.JSONDecodeError, AttributeError) as e:
            logger.warning(f"Failed entries parse for {school_id}: {e}")

    # Save raw JSON for debugging
    raw_path = None
    if save_raw and output_dir:
        raw_dir = output_dir / "raw_html"
        raw_dir.mkdir(parents=True, exist_ok=True)
        raw_path = str(raw_dir / f"{school_id}.json")
        raw_data = {
            "detail": detail,
            "staff": json.loads(staff_r.html) if not staff_r.error else None,
            "entries": json.loads(entries_r.html) if not entries_r.error else None,
        }
        Path(raw_path).write_text(
            json.dumps(raw_data, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    record = {
        "school_id": school_id,
        "school_name": detail.get("NameIHSA", ""),
        "formal_name": detail.get("NameFormal", ""),
        "school_address": detail.get("Address", ""),
        "city": detail.get("City", ""),
        "state": detail.get("State", "IL") or "IL",
        "zip_code": clean_zip(detail.get("Zip")),
        "phone": clean_phone(detail.get("Phone")),
        "fax": clean_phone(detail.get("Fax")),
        "school_website": clean_url(detail.get("URL")),
        "conference": conference,
        "division": str(detail.get("Division")) if detail.get("Division") else None,
        "classification": detail.get("PublicPrivate"),
        "enrollment": detail.get("EnrollmentString"),
        "county": detail.get("County"),
        "nickname_boys": detail.get("NicknameBoys"),
        "nickname_girls": detail.get("NicknameGirls"),
        "school_type": detail.get("schoolType"),
        "colors": detail.get("Colors"),
        "administrators": administrators,
        "activities": activities,
        "_scrape_timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "_source_url": detail_url,
        "_raw_html_path": raw_path,
    }
    return record


def export_ihsa_data(records: list[dict[str, Any]], output_dir: Path) -> None:
    """Phase 3: Export to SQLite, CSV, and JSON with separate admin table."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # Flatten records for CSV (no nested lists/dicts)
    flat_records = []
    all_admins = []
    for r in records:
        flat = {k: v for k, v in r.items() if k not in ("administrators", "activities")}
        flat["activities"] = "; ".join(r.get("activities", []))
        flat["admin_count"] = len(r.get("administrators", []))
        flat_records.append(flat)

        for admin in r.get("administrators", []):
            all_admins.append({
                "school_id": r["school_id"],
                "school_name": r["school_name"],
                **admin,
            })

    # CSV
    with CSVExporter(output_dir / "ihsa_schools.csv") as exp:
        exp.write_records(flat_records)
    with CSVExporter(output_dir / "ihsa_administrators.csv") as exp:
        exp.write_records(all_admins)

    # JSON (full nested structure)
    with JSONExporter(output_dir / "ihsa_schools.json") as exp:
        exp.write_records(records)

    # SQLite with separate tables
    db_path = output_dir / "ihsa_schools.db"
    with SQLiteExporter(db_path, table="schools") as db:
        db.write_records(flat_records)
        # Create admins table
        db.create_table("administrators", {
            "id": "INTEGER PRIMARY KEY AUTOINCREMENT",
            "school_id": "TEXT",
            "school_name": "TEXT",
            "name": "TEXT",
            "title": "TEXT",
            "email": "TEXT",
            "phone": "TEXT",
            "fax": "TEXT",
        })
        for admin in all_admins:
            db.insert_into("administrators", admin)

    logger.info(f"Exported {len(records)} schools and {len(all_admins)} admins")


async def run_ihsa_job(
    output_dir: str = "./output",
    concurrency: int = 5,
    rate_limit: float = 2.0,
    limit: int | None = None,
    resume: bool = False,
    fresh: bool = False,
    dry_run: bool = False,
    save_raw: bool = True,
) -> None:
    """Run the full IHSA school directory scrape."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    setup_logging(log_file=str(out / "scrape.log"))

    fetcher = Fetcher(FetcherConfig(
        rate_limit=rate_limit,
        burst=max(5, int(rate_limit * 2)),
        respect_robots=False,  # We're hitting their API, not crawling HTML
    ))

    checkpoint = Checkpoint(out / "ihsa_checkpoint.json")

    try:
        # Handle checkpoint
        if fresh:
            checkpoint.clear()
        elif resume and checkpoint.exists():
            checkpoint.load()
            console.print(
                f"[green]Resumed: {len(checkpoint.completed_urls)} done, "
                f"{len(checkpoint.pending_urls())} pending[/green]"
            )

        # Phase 1: Discovery
        if not checkpoint.discovered_urls:
            console.print("[bold]Phase 1: Discovering schools...[/bold]")
            urls = await discover_schools(fetcher)
            checkpoint.discovered_urls = urls
            checkpoint.save()
        else:
            urls = checkpoint.discovered_urls

        console.print(f"[green]Total schools: {len(urls)}[/green]")

        if dry_run:
            console.print("[yellow]Dry run — listing first 20 URLs:[/yellow]")
            for u in urls[:20]:
                console.print(f"  {u}")
            if len(urls) > 20:
                console.print(f"  ... and {len(urls) - 20} more")
            return

        # Phase 2: Extraction
        pending = checkpoint.pending_urls()
        if limit is not None:
            pending = pending[:limit]

        if not pending:
            console.print("[green]No pending schools to process.[/green]")
            if checkpoint.data_so_far:
                records = checkpoint.data_so_far
                console.print(f"[green]Exporting {len(records)} cached records[/green]")
                export_ihsa_data(records, out)
            return

        console.print(f"[bold]Phase 2: Extracting {len(pending)} schools...[/bold]")

        records = list(checkpoint.data_so_far)  # Start with already-scraped data
        semaphore = asyncio.Semaphore(concurrency)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Scraping schools", total=len(pending))

            async def _process(url: str) -> dict | None:
                async with semaphore:
                    result = await extract_school(fetcher, url, save_raw=save_raw, output_dir=out)
                if result:
                    checkpoint.mark_completed(url, result)
                    records.append(result)
                else:
                    checkpoint.mark_failed(url)
                progress.advance(task)

                # Periodic checkpoint save
                done = len(checkpoint.completed_urls) + len(checkpoint.failed_urls)
                if done % 50 == 0:
                    checkpoint.save()

                return result

            # Process in batches
            batch_size = 50
            for i in range(0, len(pending), batch_size):
                batch = pending[i : i + batch_size]
                await asyncio.gather(*[_process(u) for u in batch])
                checkpoint.save()

        # Phase 3: Export
        console.print(f"[bold]Phase 3: Exporting {len(records)} records...[/bold]")
        export_ihsa_data(records, out)

        # Summary
        console.print("\n[bold]━━━ Summary ━━━[/bold]")
        console.print(f"  Schools scraped:   {len(records)}")
        console.print(f"  Failed:            {len(checkpoint.failed_urls)}")
        total_admins = sum(len(r.get("administrators", [])) for r in records)
        console.print(f"  Total admins:      {total_admins}")
        total_activities = sum(len(r.get("activities", [])) for r in records)
        console.print(f"  Total activities:  {total_activities}")
        console.print(f"  Output:            {out.absolute()}")

        # Print sample record
        if records:
            console.print("\n[bold]━━━ Sample Record ━━━[/bold]")
            sample = records[0]
            for k, v in sample.items():
                if k.startswith("_"):
                    continue
                if isinstance(v, list) and len(v) > 3:
                    console.print(f"  {k}: [{v[0]}, {v[1]}, ... ({len(v)} total)]")
                else:
                    console.print(f"  {k}: {v}")

    finally:
        await fetcher.close()


# Pipeline config for generic pipeline usage (alternative entry point)
# For the IHSA job, we recommend using run_ihsa_job() directly since
# the API-based approach doesn't fit the HTML parse_list/parse_detail pattern.

class _IHSAParser:
    """Stub parser — actual logic is in run_ihsa_job()."""
    def parse_list_page(self, html): return []
    def parse_detail_page(self, html, url): return {}


def get_pipeline_config() -> PipelineConfig:
    return PipelineConfig(
        name="ihsa_schools",
        start_urls=[f"{API_BASE}/schools"],
        parser=_IHSAParser(),
        rate_limit=2.0,
        concurrency=5,
        output_dir="./output",
        output_formats=["csv", "json", "sqlite"],
        save_raw_html=True,
        discover_fn=discover_schools,
    )
