"""Bộ thu thập bài viết từ Zendesk Help Center và chuẩn hóa HTML sang Markdown."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup, Tag
from markdownify import MarkdownConverter

DEFAULT_LOCALE = "en-us"
DEFAULT_TIMEOUT_SECONDS = 30
# Các thẻ HTML cấu trúc không thuộc nội dung chính của bài viết Help Center
NOISE_TAGS = ("script", "style", "noscript", "nav", "aside", "header", "footer")
# Mẫu class/id/role để nhận diện thanh điều hướng, banner hoặc quảng cáo lồng bên trong
NOISE_PATTERN = re.compile(
    r"\b(nav|navbar|sidebar|footer|header|breadcrumb|cookie|promo|banner|ad|ads|advertisement)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ScrapedArticle:
    """Dữ liệu chuẩn hóa của một bài viết Help Center đã được scrape."""

    article_id: int
    title: str
    slug: str
    html_url: str
    updated_at: str
    markdown: str
    content_hash: str
    file_path: Path | None = None


class _CleanMarkdownConverter(MarkdownConverter):
    """Bộ chuyển đổi Markdown tùy chỉnh giữ nguyên ngôn ngữ của fenced code block."""

    def convert_pre(self, el: Tag, text: str, parent_tags: set[str]) -> str:
        """Chuyển thẻ <pre><code> sang khối code Markdown có dấu ```."""
        code_el = el.find("code")
        language = ""
        raw_code = el.get_text()

        if code_el:
            raw_code = code_el.get_text()
            for cls in code_el.get("class", []):
                if cls.startswith("language-"):
                    language = cls.removeprefix("language-")
                    break
                if cls.startswith("lang-"):
                    language = cls.removeprefix("lang-")
                    break

        raw_code = raw_code.strip("\n")
        return f"\n\n```{language}\n{raw_code}\n```\n\n"


def slugify(text: str) -> str:
    """Chuyển tiêu đề hoặc đoạn URL thành slug chữ thường an toàn cho tên file."""
    cleaned = text.strip().lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    return cleaned or "article"


def extract_slug(article: dict[str, Any], used_slugs: set[str]) -> str:
    """Tạo slug tên file duy nhất từ URL hoặc tiêu đề bài viết Zendesk."""
    html_url = str(article.get("html_url") or "")
    path_segment = urlparse(html_url).path.rstrip("/").split("/")[-1]
    # URL Zendesk có dạng: /hc/en-us/articles/<id_so>-Tieu-De-Bai-Viet
    without_id = re.sub(r"^\d+-", "", path_segment)
    base_slug = slugify(without_id or str(article.get("title") or article.get("id") or "article"))

    candidate = base_slug
    # Tránh trùng tên file bằng cách nối thêm ID bài viết Zendesk
    if candidate in used_slugs:
        article_id = article.get("id")
        candidate = f"{base_slug}-{article_id}" if article_id else f"{base_slug}-dup"
    used_slugs.add(candidate)
    return candidate


def _is_noise_element(tag: Tag) -> bool:
    """Trả về True nếu thẻ là khối nav/quảng cáo/banner cần loại bỏ khỏi HTML."""
    attrs_text = " ".join(
        [
            " ".join(tag.get("class", [])),
            str(tag.get("id") or ""),
            str(tag.get("role") or ""),
        ]
    ).strip()
    if not attrs_text:
        return False
    return bool(NOISE_PATTERN.search(attrs_text))


def _is_tracking_pixel(img: Tag) -> bool:
    """Phát hiện ảnh tracking pixel ẩn kích thước 1x1."""
    return str(img.get("width") or "").strip() == "1" or str(img.get("height") or "").strip() == "1"


def html_to_clean_markdown(html: str) -> str:
    """Làm sạch HTML bài viết và chuyển đổi sang Markdown chuẩn hóa.

    Giữ nguyên heading kiểu ATX, khối code fenced, liên kết tương đối/tuyệt đối,
    đồng thời loại bỏ script, style, thanh điều hướng, quảng cáo và tracking pixel.
    """
    if not html or not html.strip():
        return ""

    soup = BeautifulSoup(html, "html.parser")

    for tag in soup.find_all(NOISE_TAGS):
        tag.decompose()

    # Gom danh sách trước vì decompose() làm thay đổi cây DOM khi đang duyệt
    noise_candidates = [tag for tag in soup.find_all(True) if tag.attrs and _is_noise_element(tag)]
    for tag in noise_candidates:
        if tag.parent is not None:
            tag.decompose()

    for img in list(soup.find_all("img")):
        if _is_tracking_pixel(img):
            img.decompose()

    converter = _CleanMarkdownConverter(
        heading_style="ATX",
        bullets="-",
        strip=["span"],
    )
    markdown = converter.convert_soup(soup)

    # Chuẩn hóa ký tự khoảng trắng không ngắt dòng (\xa0) và gộp dòng trống thừa
    lines = [line.replace("\xa0", " ").rstrip() for line in markdown.splitlines()]
    normalized = "\n".join(lines)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized).strip()
    return normalized


def format_article_markdown(article: dict[str, Any]) -> str:
    """Xuất tài liệu Markdown đầy đủ kèm header metadata để bot trích dẫn nguồn."""
    title = str(article.get("title") or "Untitled").strip()
    html_url = str(article.get("html_url") or "").strip()
    article_id = article.get("id", "")
    updated_at = str(article.get("updated_at") or "").strip()
    body_md = html_to_clean_markdown(str(article.get("body") or ""))

    parts = [
        f"# {title}",
        "",
        f"Article URL: {html_url}",
        f"Article ID: {article_id}",
        f"Updated At: {updated_at}",
        "",
        "---",
        "",
        body_md,
    ]
    return "\n".join(parts).strip() + "\n"


def compute_content_hash(content: str) -> str:
    """Tính mã băm SHA-256 ổn định của nội dung Markdown đã chuẩn hóa."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def _is_valid_article(article: dict[str, Any]) -> bool:
    """Bỏ qua bài viết nháp (draft) hoặc thiếu nội dung HTML/đường dẫn URL."""
    if article.get("draft"):
        return False
    body = str(article.get("body") or "").strip()
    return bool(body and article.get("html_url"))


def _fetch_paginated_articles(
    session: requests.Session,
    base_url: str,
    max_articles: int,
    locale: str = DEFAULT_LOCALE,
) -> list[dict[str, Any]]:
    """Lấy danh sách bài viết đã xuất bản từ Zendesk API có hỗ trợ phân trang."""
    per_page = min(max(max_articles, 30), 100)
    next_url: str | None = (
        f"{base_url}/api/v2/help_center/{locale}/articles.json"
        f"?per_page={per_page}&sort_by=updated_at&sort_order=desc"
    )

    collected: list[dict[str, Any]] = []
    seen_ids: set[int] = set()

    while next_url and len(collected) < max_articles:
        response = session.get(next_url, timeout=DEFAULT_TIMEOUT_SECONDS)
        response.raise_for_status()
        payload = response.json()

        for article in payload.get("articles", []):
            article_id = article.get("id")
            if article_id in seen_ids or not _is_valid_article(article):
                continue
            seen_ids.add(article_id)
            collected.append(article)
            if len(collected) >= max_articles:
                break

        next_url = payload.get("next_page")

    return collected


def _fetch_search_articles(
    session: requests.Session,
    base_url: str,
    query: str,
    locale: str = DEFAULT_LOCALE,
) -> list[dict[str, Any]]:
    """Tìm kiếm bài viết Zendesk theo từ khóa để đảm bảo các chủ đề quan trọng luôn có mặt."""
    search_url = f"{base_url}/api/v2/help_center/articles/search.json"
    response = session.get(
        search_url,
        params={"query": query, "locale": locale, "per_page": 10},
        timeout=DEFAULT_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    payload = response.json()
    return [a for a in payload.get("results", []) if _is_valid_article(a)]


def scrape_articles(
    base_url: str,
    output_dir: Path,
    min_articles: int = 30,
    max_articles: int = 50,
    required_topics: tuple[str, ...] = ("youtube", "offline playback", "split screen"),
    session: requests.Session | None = None,
) -> list[ScrapedArticle]:
    """Tải bài viết từ Zendesk API, chuyển thành Markdown sạch và lưu file `<slug>.md`."""
    target_count = max(min_articles, max_articles)
    own_session = session is None
    active_session = session or requests.Session()
    active_session.headers.setdefault("User-Agent", "kb-sync-assistant/1.0")

    try:
        raw_articles = _fetch_paginated_articles(active_session, base_url, target_count)
        seen_ids = {a["id"] for a in raw_articles}

        # Bổ sung thêm các chủ đề cốt lõi (vd: hướng dẫn YouTube để chạy kiểm tra Sanity Check)
        for topic in required_topics:
            added_for_topic = 0
            for match in _fetch_search_articles(active_session, base_url, topic):
                if match["id"] not in seen_ids:
                    raw_articles.append(match)
                    seen_ids.add(match["id"])
                    added_for_topic += 1
                    if added_for_topic >= 3:
                        break
    finally:
        if own_session:
            active_session.close()

    if len(raw_articles) < min_articles:
        raise RuntimeError(
            f"Expected at least {min_articles} articles, but only scraped {len(raw_articles)}."
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    used_slugs: set[str] = set()
    scraped: list[ScrapedArticle] = []

    for article in raw_articles:
        slug = extract_slug(article, used_slugs)
        markdown = format_article_markdown(article)
        content_hash = compute_content_hash(markdown)
        file_path = output_dir / f"{slug}.md"
        file_path.write_text(markdown, encoding="utf-8")

        scraped.append(
            ScrapedArticle(
                article_id=int(article["id"]),
                title=str(article.get("title") or "").strip(),
                slug=slug,
                html_url=str(article["html_url"]).strip(),
                updated_at=str(article.get("updated_at") or "").strip(),
                markdown=markdown,
                content_hash=content_hash,
                file_path=file_path,
            )
        )

    return scraped


def main() -> None:
    """Entrypoint CLI để chạy kiểm tra riêng Bước 2 (scrape)."""
    from src.config import Settings

    settings = Settings.from_env()
    articles = scrape_articles(
        base_url=settings.zendesk_base_url,
        output_dir=settings.articles_dir,
        min_articles=settings.min_articles,
        max_articles=settings.max_articles,
    )
    youtube_articles = [a for a in articles if "youtube" in a.title.lower()]
    print(f"Scraped {len(articles)} articles into '{settings.articles_dir}'.")
    print(f"YouTube-related articles found: {len(youtube_articles)}")
    for yt in youtube_articles[:3]:
        print(f" - {yt.title} -> {yt.file_path} ({yt.html_url})")


if __name__ == "__main__":
    main()
