"""
Template for creating a new scrape-engine job.
Copy this file and implement the two parser methods.

Usage:
    python run.py custom --job scrape_engine/jobs/my_job.py --limit 3
"""

from scrape_engine.core.parser import BaseParser
from scrape_engine.core.pipeline import PipelineConfig


class MyParser(BaseParser):
    def parse_list_page(self, html: str) -> list[str]:
        """Return list of detail page URLs from an index/list page.

        Example:
            tree = self.parse(html)
            return [a.attributes['href'] for a in tree.css('a.detail-link')]
        """
        raise NotImplementedError

    def parse_detail_page(self, html: str, url: str) -> dict:
        """Return structured data dict from a single detail page.

        Example:
            tree = self.parse(html)
            return {
                'title': self.css_text(tree, 'h1'),
                'description': self.css_text(tree, '.description'),
                'price': self.css_text(tree, '.price'),
                'image_url': self.css_attr(tree, 'img.main', 'src'),
            }
        """
        raise NotImplementedError


# Job configuration
config = PipelineConfig(
    name="my-job",
    start_urls=["https://example.com/directory"],
    parser=MyParser(),
    rate_limit=2.0,          # requests per second
    concurrency=5,            # parallel fetches
    output_dir="./output",
    output_formats=["csv", "json", "sqlite"],
    checkpoint_every=50,
)
