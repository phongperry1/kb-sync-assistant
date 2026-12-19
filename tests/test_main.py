"""Unit test cho entrypoint đồng bộ hằng ngày main.py."""

from __future__ import annotations

from pathlib import Path

import main as app_main
from src.config import Settings
from src.scraper import ScrapedArticle
from src.vector_store import SyncSummary


def test_run_sync_executes_scrape_and_delta_upload(
    monkeypatch,
    tmp_path: Path,
    capsys,
) -> None:
    """Đảm bảo run_sync gọi đúng bước scrape, upload delta và in số lượng thống kê."""
    sample_article = ScrapedArticle(
        article_id=101,
        title="Sample",
        slug="sample",
        html_url="https://support.optisigns.com/hc/en-us/articles/101",
        updated_at="2026-12-18T00:00:00Z",
        markdown="# Sample",
        content_hash="abc123",
        file_path=tmp_path / "sample.md",
    )

    monkeypatch.setattr(
        app_main,
        "scrape_articles",
        lambda **kwargs: [sample_article],
    )
    monkeypatch.setattr(
        app_main,
        "sync_articles_to_store",
        lambda cfg, articles: SyncSummary(
            store_name="fileSearchStores/test",
            total_articles=len(articles),
            added=0,
            updated=0,
            skipped=1,
            files_uploaded=0,
            chunks_embedded=0,
        ),
    )

    settings = Settings(
        api_key="test-key",
        gemini_model="gemini-3.1-flash-lite",
        file_search_store_name="",
        file_search_store_display_name="kb-sync-store",
        zendesk_base_url="https://support.optisigns.com",
        min_articles=1,
        max_articles=5,
        articles_dir=tmp_path,
        state_file=tmp_path / "state.json",
        chunk_max_tokens=500,
        chunk_overlap_tokens=50,
    )

    exit_code = app_main.run_sync(settings)
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "added: 0, updated: 0, skipped: 1" in captured.out
    assert "Embedded 0 file(s) and 0 chunk(s)." in captured.out
