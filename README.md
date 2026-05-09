# scrape-engine

A professional, reusable web scraping framework. Async, rate-limited, checkpointable. No AI/LLM calls — all extraction is deterministic code. Write the scraper once, run it forever at zero marginal cost.

## What you get

- Three-phase pipeline: **discover** URLs → **extract** structured data → **export** to CSV/JSON/SQLite
- Async HTTP via `httpx` with connection pooling, retry/backoff, rotating User-Agents
- Per-domain token-bucket rate limiting
- Checkpointing: `Ctrl+C` saves progress, `--resume` picks up where you left off
- Job template: write two methods (`parse_list_page`, `parse_detail_page`), get a full pipeline
- `BaseParser` with CSS/XPath helpers, table-to-dict, email extraction, etc.

A reference implementation (IHSA school directory) ships in `scrape_engine/jobs/` and is wired up as `python run.py ihsa`.

## Setup

```bash
# Requires Python 3.11+. Using uv (recommended):
uv venv --python 3.12
source .venv/bin/activate
uv pip install -e ".[dev]"
```

## Quick Start

### Run the IHSA school directory scraper

```bash
# Scrape 5 schools (test run)
python run.py ihsa --limit 5

# Full scrape (~828 schools)
python run.py ihsa

# Resume after interruption
python run.py ihsa --resume

# Start fresh (ignore checkpoint)
python run.py ihsa --fresh

# Dry run (discover URLs only)
python run.py ihsa --dry-run

# Custom concurrency and rate limit
python run.py ihsa --concurrency 10 --rate-limit 5 --output ./my_output
```

### Output

After scraping, find the data in `./output/`:

| File | Description |
|------|-------------|
| `ihsa_schools.csv` | Flat school data (one row per school) |
| `ihsa_administrators.csv` | Admin contacts with school_id FK |
| `ihsa_schools.json` | Full nested data (admins + activities inline) |
| `ihsa_schools.db` | SQLite with `schools` and `administrators` tables |
| `raw_html/` | Raw API responses per school (for debugging) |
| `scrape.log` | Log file |

## Creating a New Job

Copy `scrape_engine/jobs/template.py` and implement two methods:

```python
from scrape_engine.core.parser import BaseParser
from scrape_engine.core.pipeline import PipelineConfig

class MyParser(BaseParser):
    def parse_list_page(self, html: str) -> list[str]:
        tree = self.parse(html)
        return [a.attributes['href'] for a in tree.css('a.item-link')]

    def parse_detail_page(self, html: str, url: str) -> dict:
        tree = self.parse(html)
        return {
            'title': self.css_text(tree, 'h1'),
            'price': self.css_text(tree, '.price'),
            'image': self.css_attr(tree, 'img.main', 'src'),
        }

config = PipelineConfig(
    name="my-job",
    start_urls=["https://example.com/listings"],
    parser=MyParser(),
    rate_limit=2.0,
    concurrency=5,
    output_dir="./output",
    output_formats=["csv", "json", "sqlite"],
)
```

Run it:

```bash
python run.py custom --job scrape_engine/jobs/my_job.py --limit 3
```

## Parser Helpers

`BaseParser` provides these helpers out of the box:

| Method | Description |
|--------|-------------|
| `parse(html)` | Parse HTML into a selectolax tree |
| `clean(text)` | Strip whitespace, normalize unicode |
| `css_text(tree, selector)` | Get text from first matching element |
| `css_texts(tree, selector)` | Get text from all matching elements |
| `css_attr(tree, selector, attr)` | Get attribute from first match |
| `css_attrs(tree, selector, attr)` | Get attribute from all matches |
| `extract_table_to_dicts(html, selector)` | Parse HTML table to list of dicts |
| `extract_meta_tags(html)` | Extract `<meta>` tags to dict |
| `extract_emails(html)` | Find emails (mailto + regex) |
| `decode_email_obfuscation(text)` | Handle `[at]`/`[dot]` patterns |

## Architecture

```
scrape_engine/
├── core/
│   ├── fetcher.py       # Async HTTP client (httpx), retry, backoff, UA rotation
│   ├── parser.py        # Base parser with CSS/XPath helpers
│   ├── pipeline.py      # Three-phase orchestrator: discover → extract → export
│   └── rate_limiter.py  # Token-bucket, per-domain rate limiting
├── exporters/
│   ├── csv_exporter.py  # Streaming CSV writer
│   ├── json_exporter.py # JSON array exporter
│   └── sqlite_exporter.py  # Auto-schema SQLite writer
├── utils/
│   ├── checkpoint.py    # Resume-from-failure support
│   ├── logging_config.py # Rich structured logging
│   └── validators.py    # Phone, zip, URL cleaning
└── jobs/
    ├── template.py      # Copy this for new jobs
    └── ihsa_schools.py  # Reference implementation (IHSA API)
```

## Features

- **Async HTTP** with connection pooling, retry (exponential backoff + jitter), and rotating User-Agents
- **Rate limiting** — token-bucket algorithm, per-domain, configurable req/sec
- **Checkpointing** — crashes don't lose progress; resume with `--resume`
- **Three output formats** — CSV, JSON, SQLite (all streamed to disk)
- **Rich progress bars** and structured logging
- **robots.txt** respect (configurable)
- **Signal handling** — Ctrl+C saves checkpoint before exit

## Tests

```bash
# Unit tests only (fast, no network)
pytest -m "not integration"

# All tests including integration (hits real APIs)
pytest

# With verbose output
pytest -v
```

## CLI Reference

```
python run.py ihsa [OPTIONS]
  --output, -o     Output directory (default: ./output)
  --concurrency, -c  Parallel fetches (default: 5)
  --rate-limit, -r   Requests per second (default: 2.0)
  --limit, -n      Scrape only first N schools
  --resume         Resume from checkpoint
  --fresh          Ignore checkpoint, start fresh
  --dry-run        Discover URLs only
  --save-raw/--no-raw  Save raw API responses (default: yes)

python run.py custom [OPTIONS]
  --job, -j        Path to job .py file (required)
  [same options as above]
```
