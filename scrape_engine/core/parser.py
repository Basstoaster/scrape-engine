"""Base parser class with CSS/XPath extraction helpers."""

from __future__ import annotations

import re
import unicodedata
from abc import ABC, abstractmethod

from selectolax.parser import HTMLParser


class BaseParser(ABC):
    """Abstract base for all scrape-engine parsers.

    Subclasses implement parse_list_page and parse_detail_page.
    Helpers for CSS selectors, table extraction, and text cleaning are provided.
    """

    def parse(self, html: str) -> HTMLParser:
        """Parse HTML string into a selectolax tree."""
        return HTMLParser(html)

    @abstractmethod
    def parse_list_page(self, html: str) -> list[str]:
        """Extract detail page URLs from a list/index page."""
        ...

    @abstractmethod
    def parse_detail_page(self, html: str, url: str) -> dict:
        """Extract structured data from a single detail page."""
        ...

    # ── Helpers ──────────────────────────────────────────────

    @staticmethod
    def clean(raw: str | None) -> str:
        """Strip whitespace, normalize unicode, collapse internal spaces."""
        if not raw:
            return ""
        text = unicodedata.normalize("NFKC", raw)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    @staticmethod
    def css_text(tree: HTMLParser, selector: str) -> str | None:
        """Get cleaned text from the first element matching a CSS selector."""
        node = tree.css_first(selector)
        if node is None:
            return None
        text = node.text(separator=" ")
        return BaseParser.clean(text) or None

    @staticmethod
    def css_texts(tree: HTMLParser, selector: str) -> list[str]:
        """Get cleaned text from all elements matching a CSS selector."""
        return [
            BaseParser.clean(n.text(separator=" "))
            for n in tree.css(selector)
            if BaseParser.clean(n.text(separator=" "))
        ]

    @staticmethod
    def css_attr(tree: HTMLParser, selector: str, attr: str) -> str | None:
        """Get an attribute from the first element matching a CSS selector."""
        node = tree.css_first(selector)
        if node is None:
            return None
        val = node.attributes.get(attr)
        return BaseParser.clean(val) if val else None

    @staticmethod
    def css_attrs(tree: HTMLParser, selector: str, attr: str) -> list[str]:
        """Get an attribute from all elements matching a CSS selector."""
        results = []
        for node in tree.css(selector):
            val = node.attributes.get(attr)
            if val:
                cleaned = BaseParser.clean(val)
                if cleaned:
                    results.append(cleaned)
        return results

    @staticmethod
    def extract_table_to_dicts(
        html: str, table_selector: str = "table"
    ) -> list[dict[str, str]]:
        """Extract an HTML table to a list of dicts (header row → keys)."""
        tree = HTMLParser(html)
        table = tree.css_first(table_selector)
        if table is None:
            return []

        rows = table.css("tr")
        if len(rows) < 2:
            return []

        headers = [
            BaseParser.clean(th.text()) for th in rows[0].css("th, td")
        ]
        results = []
        for row in rows[1:]:
            cells = [BaseParser.clean(td.text()) for td in row.css("td")]
            if cells:
                results.append(dict(zip(headers, cells)))
        return results

    @staticmethod
    def extract_meta_tags(html: str) -> dict[str, str]:
        """Extract <meta> tags into a dict keyed by name or property."""
        tree = HTMLParser(html)
        meta = {}
        for tag in tree.css("meta"):
            key = tag.attributes.get("name") or tag.attributes.get("property")
            val = tag.attributes.get("content")
            if key and val:
                meta[key] = val
        return meta

    @staticmethod
    def decode_email_obfuscation(text: str) -> str:
        """Handle common email obfuscation patterns."""
        text = text.replace("[at]", "@").replace("[AT]", "@")
        text = text.replace("[dot]", ".").replace("[DOT]", ".")
        text = text.replace(" at ", "@").replace(" dot ", ".")
        text = re.sub(r"\s*@\s*", "@", text)
        text = re.sub(r"\s*\.\s*(?=\w+$)", ".", text)
        return text.strip()

    @staticmethod
    def extract_emails(html: str) -> list[str]:
        """Extract email addresses from HTML, handling mailto: links and common obfuscation."""
        tree = HTMLParser(html)
        emails = set()

        # mailto: links
        for a in tree.css("a[href]"):
            href = a.attributes.get("href", "")
            if href.startswith("mailto:"):
                email = href.replace("mailto:", "").split("?")[0].strip()
                if email:
                    emails.add(email)

        # Regex on raw text
        text = tree.text()
        pattern = r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"
        for match in re.findall(pattern, text):
            emails.add(match)

        return list(emails)
