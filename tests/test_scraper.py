from __future__ import annotations

from src.scraper import extract_slug, format_article_markdown, html_to_clean_markdown


def test_html_to_clean_markdown_preserves_headings_links_and_code_blocks() -> None:
    html = """
    <nav class="navbar">Navigation should be removed</nav>
    <div class="advertisement">Buy now!</div>
    <h2>Setup Guide</h2>
    <p>Read&nbsp;<a href="/hc/en-us/articles/123-getting-started">Getting Started</a> first.</p>
    <pre><code class="language-json">{"key": "value"}</code></pre>
    <script>console.log("tracking")</script>
    <img src="https://example.com/pixel.png" width="1" height="1" />
    """

    md = html_to_clean_markdown(html)

    assert "Navigation should be removed" not in md
    assert "Buy now!" not in md
    assert "tracking" not in md
    assert "pixel.png" not in md
    assert "## Setup Guide" in md
    assert "\xa0" not in md
    assert "Read [Getting Started](/hc/en-us/articles/123-getting-started)" in md
    assert '```json\n{"key": "value"}\n```' in md


def test_extract_slug_handles_zendesk_urls_and_collisions() -> None:
    used: set[str] = set()
    first = extract_slug(
        {"id": 101, "title": "YouTube App", "html_url": "https://support.optisigns.com/hc/en-us/articles/4401-How-to-add-YouTube"},
        used,
    )
    second = extract_slug(
        {"id": 102, "title": "YouTube App", "html_url": "https://support.optisigns.com/hc/en-us/articles/4402-How-to-add-YouTube"},
        used,
    )

    assert first == "how-to-add-youtube"
    assert second == "how-to-add-youtube-102"


def test_format_article_markdown_includes_article_url_header() -> None:
    doc = format_article_markdown(
        {
            "id": 99,
            "title": "How to add a YouTube video",
            "html_url": "https://support.optisigns.com/hc/en-us/articles/99-How-to-add-a-YouTube-video",
            "updated_at": "2026-12-01T00:00:00Z",
            "body": "<h3>Steps</h3><p>Paste the link.</p>",
        }
    )

    assert doc.startswith("# How to add a YouTube video\n")
    assert "Article URL: https://support.optisigns.com/hc/en-us/articles/99-How-to-add-a-YouTube-video" in doc
    assert "### Steps" in doc
    assert "Paste the link." in doc
