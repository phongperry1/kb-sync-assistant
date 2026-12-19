"""Quản lý Gemini File Search Store, upload qua Python API và đồng bộ delta."""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from google import genai
from google.genai import errors, types

from src.chunker import count_chunks
from src.config import Settings
from src.scraper import ScrapedArticle, compute_content_hash

# System prompt nguyên văn theo yêu cầu đề bài
SYSTEM_PROMPT = (
    "You are OptiBot, the customer-support bot for OptiSigns.com.\n"
    "• Tone: helpful, factual, concise.\n"
    "• Only answer using the uploaded docs.\n"
    "• Max 5 bullet points; else link to the doc.\n"
    '• Cite up to 3 "Article URL:" lines per reply.'
)

POLL_INTERVAL_SECONDS = 2.0
OPERATION_TIMEOUT_SECONDS = 180.0
DEFAULT_MAX_WORKERS = 4
# Các mã trạng thái HTTP tạm thời có thể thử lại bằng exponential backoff
TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}
# Tiền tố header metadata gắn ở đầu mỗi file Markdown đã scrape
HEADER_PREFIXES = {
    "Article URL:": "article_url",
    "Article ID:": "article_id",
    "Updated At:": "updated_at",
}

T = TypeVar("T")


@dataclass(frozen=True)
class RemoteDocument:
    """Metadata của một tài liệu đang lưu trên Gemini File Search Store."""

    name: str
    display_name: str
    article_id: str
    content_hash: str
    updated_at: str
    article_url: str


@dataclass(frozen=True)
class DeltaPlan:
    """Kết quả phân loại thay đổi của bài viết so với store từ xa."""

    added: list[ScrapedArticle]
    updated: list[tuple[ScrapedArticle, list[RemoteDocument]]]
    skipped: list[ScrapedArticle]


@dataclass(frozen=True)
class SyncSummary:
    """Tổng hợp số lượng sau một lần chạy đồng bộ."""

    store_name: str
    total_articles: int
    added: int
    updated: int
    skipped: int
    files_uploaded: int
    chunks_embedded: int


def create_client(api_key: str) -> genai.Client:
    """Khởi tạo Google GenAI client đã xác thực bằng API key."""
    if not api_key:
        raise ValueError("Missing API key. Set GEMINI_API_KEY or API_KEY in environment.")
    return genai.Client(api_key=api_key)


def _with_retry(
    operation: Callable[[], T],
    max_attempts: int = 3,
    base_delay_seconds: float = 2.0,
) -> T:
    """Thử lại các lỗi tạm thời từ Gemini API (429/5xx) theo cơ chế exponential backoff."""
    for attempt in range(1, max_attempts + 1):
        try:
            return operation()
        except errors.APIError as exc:
            status_code = getattr(exc, "code", None)
            if status_code not in TRANSIENT_STATUS_CODES or attempt == max_attempts:
                raise
            time.sleep(base_delay_seconds * (2 ** (attempt - 1)))
    raise RuntimeError("Unreachable retry loop exit")


def get_or_create_store(
    client: genai.Client,
    store_name: str = "",
    display_name: str = "kb-sync-store",
    create_if_missing: bool = True,
) -> types.FileSearchStore:
    """Lấy File Search Store theo resource name hoặc display name, tùy chọn tạo mới nếu chưa có."""
    if store_name:
        return client.file_search_stores.get(name=store_name)

    for existing in client.file_search_stores.list():
        if existing.display_name == display_name:
            return existing

    if not create_if_missing:
        raise LookupError(
            f"File Search Store '{display_name}' not found. Run sync/upload first."
        )
    return client.file_search_stores.create(config={"display_name": display_name})


def _extract_metadata_map(doc: types.Document) -> dict[str, str]:
    """Chuyển danh sách custom_metadata của Gemini Document thành dict key->value."""
    result: dict[str, str] = {}
    for item in doc.custom_metadata or []:
        if not item.key:
            continue
        if item.string_value is not None:
            result[item.key] = item.string_value
        elif item.numeric_value is not None:
            result[item.key] = str(item.numeric_value)
    return result


def list_remote_documents(
    client: genai.Client,
    store_name: str,
) -> dict[str, list[RemoteDocument]]:
    """Liệt kê toàn bộ tài liệu trong File Search Store, gom nhóm theo `article_id`."""
    grouped: dict[str, list[RemoteDocument]] = {}
    for doc in client.file_search_stores.documents.list(parent=store_name):
        meta = _extract_metadata_map(doc)
        article_id = meta.get("article_id") or (doc.display_name or doc.name or "")
        record = RemoteDocument(
            name=doc.name or "",
            display_name=doc.display_name or "",
            article_id=article_id,
            content_hash=meta.get("content_hash", ""),
            updated_at=meta.get("updated_at", ""),
            article_url=meta.get("article_url", ""),
        )
        grouped.setdefault(article_id, []).append(record)
    return grouped


def compute_delta(
    articles: list[ScrapedArticle],
    remote_docs: dict[str, list[RemoteDocument]],
) -> DeltaPlan:
    """Phân loại bài viết thành added, updated hoặc skipped dựa trên hash và `updated_at`."""
    added: list[ScrapedArticle] = []
    updated: list[tuple[ScrapedArticle, list[RemoteDocument]]] = []
    skipped: list[ScrapedArticle] = []

    for article in articles:
        existing_list = remote_docs.get(str(article.article_id))
        if not existing_list:
            added.append(article)
            continue

        # Xem các bản ghi bị trùng trên remote (len > 1) là updated để tự dọn bản cũ
        latest = existing_list[0]
        is_unchanged = (
            len(existing_list) == 1
            and latest.content_hash == article.content_hash
            and latest.updated_at == article.updated_at
        )
        if is_unchanged:
            skipped.append(article)
        else:
            updated.append((article, existing_list))

    return DeltaPlan(added=added, updated=updated, skipped=skipped)


def _wait_for_operation(
    client: genai.Client,
    operation: types.UploadToFileSearchStoreOperation,
) -> types.UploadToFileSearchStoreOperation:
    """Theo dõi (poll) tác vụ upload/index chạy bất đồng bộ của Gemini cho tới khi hoàn tất."""
    deadline = time.monotonic() + OPERATION_TIMEOUT_SECONDS
    current = operation

    while not current.done:
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Timed out waiting for upload operation: {current.name}")
        time.sleep(POLL_INTERVAL_SECONDS)
        current = client.operations.get(current)

    if current.error:
        raise RuntimeError(f"Upload operation failed: {current.error}")
    return current


def upload_article(
    client: genai.Client,
    store_name: str,
    article: ScrapedArticle,
    chunk_max_tokens: int = 500,
    chunk_overlap_tokens: int = 50,
) -> int:
    """Upload một bài Markdown lên store qua API và trả về số lượng chunk đã embed."""
    if not article.file_path or not article.file_path.exists():
        raise FileNotFoundError(f"Missing Markdown file for article {article.article_id}")

    def _submit_and_wait() -> None:
        operation = client.file_search_stores.upload_to_file_search_store(
            file=str(article.file_path),
            file_search_store_name=store_name,
            config={
                "display_name": article.slug,
                "mime_type": "text/markdown",
                "chunking_config": {
                    "white_space_config": {
                        "max_tokens_per_chunk": chunk_max_tokens,
                        "max_overlap_tokens": chunk_overlap_tokens,
                    }
                },
                "custom_metadata": [
                    {"key": "article_id", "string_value": str(article.article_id)},
                    {"key": "slug", "string_value": article.slug},
                    {"key": "content_hash", "string_value": article.content_hash},
                    {"key": "updated_at", "string_value": article.updated_at},
                    {"key": "article_url", "string_value": article.html_url},
                ],
            },
        )
        _wait_for_operation(client, operation)

    _with_retry(_submit_and_wait)
    return count_chunks(
        article.markdown,
        max_tokens=chunk_max_tokens,
        overlap_tokens=chunk_overlap_tokens,
    )


def delete_remote_documents(
    client: genai.Client,
    docs: list[RemoteDocument],
) -> None:
    """Xóa các phiên bản tài liệu cũ đã bị thay thế khỏi File Search Store."""
    for doc in docs:
        if not doc.name:
            continue
        try:
            _with_retry(
                lambda name=doc.name: client.file_search_stores.documents.delete(
                    name=name,
                    config=types.DeleteDocumentConfig(force=True),
                )
            )
        except Exception as exc:
            # Bản mới đã được index xong; nếu xóa bản cũ lỗi thì lần sync sau sẽ tự dọn
            print(f"Warning: failed to delete superseded doc {doc.name}: {exc}", file=sys.stderr)


def _save_state_snapshot(
    state_file: Path,
    store_name: str,
    articles: list[ScrapedArticle],
) -> None:
    """Lưu bản chụp JSON cục bộ danh sách bài đã đồng bộ để tiện kiểm tra/debug."""
    payload = {
        "store_name": store_name,
        "articles": {
            str(a.article_id): {
                "slug": a.slug,
                "html_url": a.html_url,
                "updated_at": a.updated_at,
                "content_hash": a.content_hash,
            }
            for a in articles
        },
    }
    state_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def sync_articles_to_store(
    settings: Settings,
    articles: list[ScrapedArticle],
    client: genai.Client | None = None,
    max_workers: int = DEFAULT_MAX_WORKERS,
) -> SyncSummary:
    """Đồng bộ delta các bài viết Markdown lên Gemini File Search Store.

    Lấy `custom_metadata` từ xa làm nguồn dữ liệu gốc để các container không trạng thái
    (Docker/CI cron job) vẫn bỏ qua chính xác các bài không đổi giữa các lần chạy.
    """
    active_client = client or create_client(settings.api_key)
    store = get_or_create_store(
        active_client,
        store_name=settings.file_search_store_name,
        display_name=settings.file_search_store_display_name,
    )
    store_name = store.name or ""
    remote_docs = list_remote_documents(active_client, store_name)
    plan = compute_delta(articles, remote_docs)

    tasks: list[tuple[ScrapedArticle, list[RemoteDocument]]] = [
        (article, []) for article in plan.added
    ] + list(plan.updated)

    total_chunks = 0
    files_uploaded = 0

    if tasks:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_map = {
                executor.submit(
                    upload_article,
                    active_client,
                    store_name,
                    article,
                    settings.chunk_max_tokens,
                    settings.chunk_overlap_tokens,
                ): old_docs
                for article, old_docs in tasks
            }

            # Chỉ xóa bản cũ sau khi bản thay thế mới đã upload và index thành công
            for future in as_completed(future_map):
                old_docs = future_map[future]
                total_chunks += future.result()
                files_uploaded += 1
                if old_docs:
                    delete_remote_documents(active_client, old_docs)

    _save_state_snapshot(settings.state_file, store_name, articles)

    return SyncSummary(
        store_name=store_name,
        total_articles=len(articles),
        added=len(plan.added),
        updated=len(plan.updated),
        skipped=len(plan.skipped),
        files_uploaded=files_uploaded,
        chunks_embedded=total_chunks,
    )


def _parse_article_headers(lines: list[str]) -> dict[str, str]:
    """Đọc các dòng header metadata ở đầu file Markdown đã scrape."""
    metadata: dict[str, str] = {}
    for line in lines[1:10]:
        for prefix, key in HEADER_PREFIXES.items():
            if line.startswith(prefix):
                metadata[key] = line.removeprefix(prefix).strip()
                break
    return metadata


def load_articles_from_dir(articles_dir: Path) -> list[ScrapedArticle]:
    """Tải lại danh sách bài Markdown từ ổ đĩa để chạy upload độc lập."""
    if not articles_dir.exists():
        raise FileNotFoundError(f"Articles directory not found: {articles_dir}")

    loaded: list[ScrapedArticle] = []
    for path in sorted(articles_dir.glob("*.md")):
        content = path.read_text(encoding="utf-8")
        lines = content.splitlines()
        title = lines[0].removeprefix("# ").strip() if lines else path.stem
        metadata = _parse_article_headers(lines)

        raw_id = metadata.get("article_id", "")
        if not raw_id.isdigit():
            raise ValueError(f"Missing numeric Article ID header in {path}")

        loaded.append(
            ScrapedArticle(
                article_id=int(raw_id),
                title=title,
                slug=path.stem,
                html_url=metadata.get("article_url", ""),
                updated_at=metadata.get("updated_at", ""),
                markdown=content,
                content_hash=compute_content_hash(content),
                file_path=path,
            )
        )
    return loaded


def _extract_citations(response: types.GenerateContentResponse) -> list[str]:
    """Trích xuất danh sách tên tài liệu duy nhất từ grounding metadata của Gemini."""
    if not response.candidates:
        return []
    grounding = response.candidates[0].grounding_metadata
    if not grounding or not grounding.grounding_chunks:
        return []

    titles = [
        ctx.title
        for chunk in grounding.grounding_chunks
        if (ctx := getattr(chunk, "retrieved_context", None)) and getattr(ctx, "title", None)
    ]
    return list(dict.fromkeys(titles))


def ask_assistant(
    client: genai.Client,
    model: str,
    store_name: str,
    question: str,
) -> tuple[str, list[str]]:
    """Truy vấn Gemini dựa trên File Search Store kèm system prompt nguyên văn."""
    response = _with_retry(
        lambda: client.models.generate_content(
            model=model,
            contents=question,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.2,
                tools=[
                    types.Tool(
                        file_search=types.FileSearch(
                            file_search_store_names=[store_name]
                        )
                    )
                ],
            ),
        )
    )
    return (response.text or "").strip(), _extract_citations(response)


def main() -> None:
    """Entrypoint CLI để upload các file Markdown cục bộ lên Gemini File Search Store."""
    settings = Settings.from_env()
    articles = load_articles_from_dir(settings.articles_dir)
    summary = sync_articles_to_store(settings, articles)
    print(f"Store: {summary.store_name}")
    print(
        f"Sync summary -> added: {summary.added}, updated: {summary.updated}, "
        f"skipped: {summary.skipped}"
    )
    print(
        f"Embedded {summary.files_uploaded} file(s) and "
        f"{summary.chunks_embedded} chunk(s)."
    )


if __name__ == "__main__":
    main()
