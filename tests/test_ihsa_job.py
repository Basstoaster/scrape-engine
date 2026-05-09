"""Tests for IHSA school directory job."""

import json
import tempfile
from pathlib import Path

import pytest

from scrape_engine.utils.checkpoint import Checkpoint
from scrape_engine.utils.validators import clean_phone, clean_url, clean_zip


FIXTURES_DIR = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


class TestIHSAFixtures:
    """Unit tests using saved API response fixtures."""

    def test_detail_parsing(self):
        data = load_fixture("school_0101.json")
        detail = data["detail"]
        assert detail["NameIHSA"] == "Abingdon (A.-Avon)"
        assert detail["NameFormal"] == "Abingdon-Avon High School"
        assert detail["Address"] == "600 W. Martin"
        assert detail["City"] == "Abingdon"
        assert detail["Zip"] == "61410"
        assert clean_phone(detail["Phone"]) == "(309) 462-2338"
        assert clean_url(detail["URL"]) is not None

    def test_staff_parsing(self):
        data = load_fixture("school_0101.json")
        staff = data["staff"]["data"]
        admin_list = staff.get("Administration", [])
        assert len(admin_list) > 0
        first = admin_list[0]
        assert "Name" in first
        assert "DefaultTitle" in first
        assert "HasEmail" in first

    def test_entries_parsing(self):
        data = load_fixture("school_0101.json")
        entries = data["entries"]["data"]
        assert len(entries) > 0
        activity_names = sorted(set(e["ActivityName"] for e in entries))
        assert len(activity_names) > 0
        # Should have common sports
        all_names = " ".join(activity_names).lower()
        assert "basketball" in all_names or "football" in all_names

    def test_conferences(self):
        data = load_fixture("school_0101.json")
        detail = data["detail"]
        conferences = detail.get("Conferences", [])
        assert len(conferences) > 0
        assert conferences[0]["ConferenceName"]

    def test_second_school(self):
        data = load_fixture("school_0102.json")
        detail = data["detail"]
        assert detail["SchoolID"]
        assert detail["NameFormal"]
        assert detail["City"]

    def test_third_school(self):
        data = load_fixture("school_0104.json")
        detail = data["detail"]
        assert detail["SchoolID"] == "0104"
        assert detail["City"] == "Albion"


class TestCheckpoint:
    def test_save_and_load(self):
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = f.name

        cp = Checkpoint(path)
        cp.discovered_urls = ["url1", "url2", "url3"]
        cp.mark_completed("url1", {"name": "test"})
        cp.mark_failed("url2")
        cp.save()

        cp2 = Checkpoint(path)
        cp2.load()
        assert cp2.discovered_urls == ["url1", "url2", "url3"]
        assert cp2.completed_urls == ["url1"]
        assert cp2.failed_urls == ["url2"]
        assert cp2.pending_urls() == ["url3"]
        assert len(cp2.data_so_far) == 1

        Path(path).unlink()

    def test_clear(self):
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = f.name

        cp = Checkpoint(path)
        cp.discovered_urls = ["url1"]
        cp.save()
        assert Path(path).exists()

        cp.clear()
        assert not Path(path).exists()
        assert cp.discovered_urls == []


@pytest.mark.integration
class TestIHSAIntegration:
    """Integration tests that hit the real IHSA API. Run with: pytest -m integration"""

    @pytest.mark.asyncio
    async def test_discover_schools(self):
        from scrape_engine.core.fetcher import Fetcher, FetcherConfig
        from scrape_engine.jobs.ihsa_schools import discover_schools

        fetcher = Fetcher(FetcherConfig(respect_robots=False, rate_limit=5.0))
        try:
            urls = await discover_schools(fetcher)
            assert len(urls) > 700  # Should be ~828
            assert all("api.ihsa.org" in u for u in urls)
        finally:
            await fetcher.close()

    @pytest.mark.asyncio
    async def test_extract_single_school(self):
        from scrape_engine.core.fetcher import Fetcher, FetcherConfig
        from scrape_engine.jobs.ihsa_schools import API_BASE, extract_school

        fetcher = Fetcher(FetcherConfig(respect_robots=False, rate_limit=5.0))
        try:
            url = f"{API_BASE}/schools/0101"
            record = await extract_school(fetcher, url)
            assert record is not None
            assert record["school_id"] == "0101"
            assert record["school_name"]
            assert record["city"] == "Abingdon"
            assert record["state"] == "IL"
            assert len(record["administrators"]) > 0
            assert len(record["activities"]) > 0
            # Check admin has email
            admin_with_email = [a for a in record["administrators"] if a.get("email")]
            assert len(admin_with_email) > 0
        finally:
            await fetcher.close()

    @pytest.mark.asyncio
    async def test_full_pipeline_3_schools(self):
        import tempfile
        from scrape_engine.jobs.ihsa_schools import run_ihsa_job

        with tempfile.TemporaryDirectory() as tmpdir:
            await run_ihsa_job(
                output_dir=tmpdir,
                concurrency=3,
                rate_limit=5.0,
                limit=3,
                fresh=True,
                save_raw=False,
            )
            # Verify outputs exist
            assert (Path(tmpdir) / "ihsa_schools.csv").exists()
            assert (Path(tmpdir) / "ihsa_schools.json").exists()
            assert (Path(tmpdir) / "ihsa_schools.db").exists()

            # Verify JSON content
            records = json.loads(
                (Path(tmpdir) / "ihsa_schools.json").read_text()
            )
            assert len(records) == 3
            for r in records:
                assert r["school_name"]
                assert r["city"]
                assert r["state"] == "IL"
