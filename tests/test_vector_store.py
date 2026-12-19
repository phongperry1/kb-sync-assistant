"""Unit test cho bộ chia chunk, phát hiện thay đổi delta và đọc header metadata."""

from __future__ import annotations

from pathlib import Path
import pytest

from src.chunker import chunk_text, count_chunks
from src.scraper import ScrapedArticle
from src.vector_store import RemoteDocument, compute_delta, load_articles_from_dir


def test_chunk_text_respects_max_tokens_and_overlap() -> None:
    """Kiểm tra biên cắt chunk và số token chồng lấp (overlap)."""
    words = [f"w{i}" for i in range(12)]
    text = " ".join(words)

    chunks = chunk_text(text, max_tokens=5, overlap_tokens=2)

    assert len(chunks) == 4
    assert chunks[0] == "w0 w1 w2 w3 w4"
    assert chunks[1] == "w3 w4 w5 w6 w7"
    assert chunks[2] == "w6 w7 w8 w9 w10"
    assert chunks[3] == "w9 w10 w11"
    assert count_chunks(text, max_tokens=5, overlap_tokens=2) == 4


def test_count_chunks_matches_chunk_text_across_lengths() -> None:
    """Kiểm tra công thức đếm O(1) khớp hoàn toàn với chunk_text() qua nhiều độ dài."""
    for total in (0, 1, 5, 6, 11, 12, 53):
        text = " ".join(f"tok{i}" for i in range(total))
        assert count_chunks(text, max_tokens=5, overlap_tokens=2) == len(
            chunk_text(text, max_tokens=5, overlap_tokens=2)
        )


def test_chunk_text_validates_parameters() -> None:
    """Kiểm tra báo lỗi ValueError khi max_tokens/overlap_tokens không hợp lệ."""
    with pytest.raises(ValueError):
        chunk_text("hello world", max_tokens=0, overlap_tokens=0)
    with pytest.raises(ValueError):
        chunk_text("hello world", max_tokens=5, overlap_tokens=5)


def test_compute_delta_detects_added_updated_and_skipped() -> None:
    """Kiểm tra phân loại bài mới, bài cập nhật, bản ghi trùng và bài không đổi."""
    a_new = ScrapedArticle(
        article_id=1,
        title="New Article",
        slug="new-article",
        html_url="https://support.optisigns.com/hc/en-us/articles/1",
        updated_at="2026-12-18T00:00:00Z",
        markdown="# New",
        content_hash="hash-1",
    )
    a_updated = ScrapedArticle(
        article_id=2,
        title="Updated Article",
        slug="updated-article",
        html_url="https://support.optisigns.com/hc/en-us/articles/2",
        updated_at="2026-12-18T01:00:00Z",
        markdown="# Updated v2",
        content_hash="hash-2-new",
    )
    a_same = ScrapedArticle(
        article_id=3,
        title="Same Article",
        slug="same-article",
        html_url="https://support.optisigns.com/hc/en-us/articles/3",
        updated_at="2026-12-17T00:00:00Z",
        markdown="# Same",
        content_hash="hash-3",
    )
    a_dup = ScrapedArticle(
        article_id=4,
        title="Duplicate Remote Article",
        slug="dup-article",
        html_url="https://support.optisigns.com/hc/en-us/articles/4",
        updated_at="2026-12-17T00:00:00Z",
        markdown="# Dup",
        content_hash="hash-4",
    )

    remote = {
        "2": [
            RemoteDocument(
                name="fileSearchStores/s1/documents/d2",
                display_name="updated-article",
                article_id="2",
                content_hash="hash-2-old",
                updated_at="2026-12-17T00:00:00Z",
                article_url=a_updated.html_url,
            )
        ],
        "3": [
            RemoteDocument(
                name="fileSearchStores/s1/documents/d3",
                display_name="same-article",
                article_id="3",
                content_hash="hash-3",
                updated_at="2026-12-17T00:00:00Z",
                article_url=a_same.html_url,
            )
        ],
        "4": [
            RemoteDocument(
                name="fileSearchStores/s1/documents/d4a",
                display_name="dup-article",
                article_id="4",
                content_hash="hash-4",
                updated_at="2026-12-17T00:00:00Z",
                article_url=a_dup.html_url,
            ),
            RemoteDocument(
                name="fileSearchStores/s1/documents/d4b",
                display_name="dup-article",
                article_id="4",
                content_hash="hash-4",
                updated_at="2026-12-17T00:00:00Z",
                article_url=a_dup.html_url,
            ),
        ],
    }

    plan = compute_delta([a_new, a_updated, a_same, a_dup], remote)

    assert [a.article_id for a in plan.added] == [1]
    assert [a.article_id for a, _ in plan.updated] == [2, 4]
    assert [a.article_id for a in plan.skipped] == [3]


def test_load_articles_from_dir_parses_headers(tmp_path: Path) -> None:
    """Kiểm tra đọc đúng header Article ID và Article URL từ file Markdown đã lưu."""
    md_file = tmp_path / "youtube-guide.md"
    md_file.write_text(
        "# How to Use YouTube\n\n"
        "Article URL: https://support.optisigns.com/hc/en-us/articles/42\n"
        "Article ID: 42\n"
        "Updated At: 2026-12-18T00:00:00Z\n\n"
        "Body text.\n",
        encoding="utf-8",
    )

    loaded = load_articles_from_dir(tmp_path)

    assert len(loaded) == 1
    assert loaded[0].article_id == 42
    assert loaded[0].slug == "youtube-guide"
    assert loaded[0].html_url == "https://support.optisigns.com/hc/en-us/articles/42"
