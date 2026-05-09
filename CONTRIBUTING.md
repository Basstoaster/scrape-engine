# Contributing

Thanks for considering a contribution.

## Quick start

```bash
git clone https://github.com/Basstoaster/scrape-engine.git
cd scrape-engine
uv venv --python 3.12
source .venv/bin/activate
uv pip install -e ".[dev]"
pytest -m "not integration"
```

## Adding a new scraping job

1. Copy `scrape_engine/jobs/template.py` → `scrape_engine/jobs/my_job.py` (or put it in `examples/` if it's just a reference).
2. Implement `parse_list_page` and `parse_detail_page` on a `BaseParser` subclass.
3. Define a `PipelineConfig` named `config` at module level.
4. Run with `python run.py custom --job scrape_engine/jobs/my_job.py --limit 3`.

See `scrape_engine/jobs/ihsa_schools.py` for a full reference implementation.

## Code style

- Async-first: HTTP via `httpx.AsyncClient`, parsing via `selectolax`.
- Keep parsers stateless — pure functions of HTML in, dicts out.
- Be polite: default rate limits should err on the slow side. Respect `robots.txt`.
- No hardcoded credentials or PII in committed code, fixtures, or output.

## Tests

- Unit tests live in `tests/` and run without network: `pytest -m "not integration"`.
- Integration tests hit real APIs (currently IHSA). Mark with `@pytest.mark.integration` and run sparingly: `pytest -m integration`.
- Fixtures (`tests/fixtures/`) should be small HTML/JSON snippets — no real PII.

## Pull request checklist

- [ ] `pytest -m "not integration"` passes
- [ ] No new entries under `output/`, `__pycache__/`, `.venv/`, or other gitignored paths
- [ ] No credentials, API keys, or PII in committed files
- [ ] If adding a job for a paid/auth-walled site, document credential handling in the job's docstring (do NOT commit credentials)
- [ ] README updated if user-facing behavior changed

## Filing issues

Include:
- What you ran (full command)
- What you expected
- What happened (paste error + relevant log lines)
- Python version and OS

## Legal

By submitting a PR you agree your contribution is licensed under the project's MIT license.

Be considerate of the sites you scrape. Respect their terms of service and robots.txt.
