"""Tests for parser base class and helpers."""

import pytest

from scrape_engine.core.parser import BaseParser


class ConcreteParser(BaseParser):
    """Minimal concrete parser for testing helpers."""

    def parse_list_page(self, html):
        return []

    def parse_detail_page(self, html, url):
        return {}


@pytest.fixture
def parser():
    return ConcreteParser()


class TestClean:
    def test_strips_whitespace(self):
        assert BaseParser.clean("  hello  world  ") == "hello world"

    def test_normalizes_unicode(self):
        assert BaseParser.clean("\uff21\uff22") == "AB"

    def test_empty_input(self):
        assert BaseParser.clean("") == ""
        assert BaseParser.clean(None) == ""


class TestCSSHelpers:
    def test_css_text(self, parser):
        html = "<div><h1>Hello World</h1><p>Paragraph</p></div>"
        tree = parser.parse(html)
        assert BaseParser.css_text(tree, "h1") == "Hello World"
        assert BaseParser.css_text(tree, "h2") is None

    def test_css_texts(self, parser):
        html = "<ul><li>A</li><li>B</li><li>C</li></ul>"
        tree = parser.parse(html)
        assert BaseParser.css_texts(tree, "li") == ["A", "B", "C"]

    def test_css_attr(self, parser):
        html = '<a href="https://example.com" class="link">Click</a>'
        tree = parser.parse(html)
        assert BaseParser.css_attr(tree, "a", "href") == "https://example.com"
        assert BaseParser.css_attr(tree, "a", "data-x") is None

    def test_css_attrs(self, parser):
        html = '<div><a href="/a">A</a><a href="/b">B</a></div>'
        tree = parser.parse(html)
        assert BaseParser.css_attrs(tree, "a", "href") == ["/a", "/b"]


class TestTableExtraction:
    def test_basic_table(self):
        html = """
        <table>
            <tr><th>Name</th><th>Age</th></tr>
            <tr><td>Alice</td><td>30</td></tr>
            <tr><td>Bob</td><td>25</td></tr>
        </table>
        """
        result = BaseParser.extract_table_to_dicts(html)
        assert len(result) == 2
        assert result[0] == {"Name": "Alice", "Age": "30"}
        assert result[1] == {"Name": "Bob", "Age": "25"}

    def test_no_table(self):
        assert BaseParser.extract_table_to_dicts("<div>No table</div>") == []

    def test_empty_table(self):
        assert BaseParser.extract_table_to_dicts("<table><tr><th>X</th></tr></table>") == []


class TestMetaTags:
    def test_extract_meta(self):
        html = """
        <html><head>
            <meta name="description" content="Test page">
            <meta property="og:title" content="OG Title">
        </head></html>
        """
        meta = BaseParser.extract_meta_tags(html)
        assert meta["description"] == "Test page"
        assert meta["og:title"] == "OG Title"


class TestEmailExtraction:
    def test_mailto_link(self):
        html = '<a href="mailto:test@example.com">Email</a>'
        emails = BaseParser.extract_emails(html)
        assert "test@example.com" in emails

    def test_plain_text_email(self):
        html = "<p>Contact us at info@example.com for help.</p>"
        emails = BaseParser.extract_emails(html)
        assert "info@example.com" in emails

    def test_obfuscation(self):
        assert BaseParser.decode_email_obfuscation("user[at]example[dot]com") == "user@example.com"
        assert BaseParser.decode_email_obfuscation("user[AT]example[DOT]com") == "user@example.com"


class TestValidators:
    def test_clean_phone(self):
        from scrape_engine.utils.validators import clean_phone
        assert clean_phone("3094622338") == "(309) 462-2338"
        assert clean_phone("(309) 462-2338") == "(309) 462-2338"
        assert clean_phone("1-309-462-2338") == "(309) 462-2338"
        assert clean_phone(None) is None

    def test_clean_zip(self):
        from scrape_engine.utils.validators import clean_zip
        assert clean_zip("61410") == "61410"
        assert clean_zip("61410-1234") == "61410-1234"
        assert clean_zip(None) is None

    def test_clean_url(self):
        from scrape_engine.utils.validators import clean_url
        assert clean_url("www.example.com") == "https://www.example.com"
        assert clean_url("https://example.com") == "https://example.com"
        assert clean_url(None) is None
