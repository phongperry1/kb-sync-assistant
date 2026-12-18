from __future__ import annotations

import sys
from datetime import datetime, timezone

from src.config import Settings
from src.scraper import scrape_articles
from src.vector_store import sync_articles_to_store


def run_sync(settings: Settings | None = None) -> int:
    cfg = settings or Settings.from_env()
    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{started_at}] Starting KB sync job...", flush=True)

    articles = scrape_articles(
        base_url=cfg.zendesk_base_url,
        output_dir=cfg.articles_dir,
        min_articles=cfg.min_articles,
        max_articles=cfg.max_articles,
    )
    print(f"Scraped {len(articles)} article(s) from {cfg.zendesk_base_url}", flush=True)

    summary = sync_articles_to_store(cfg, articles)
    print(f"Store: {summary.store_name}", flush=True)
    print(
        f"Sync counts -> added: {summary.added}, "
        f"updated: {summary.updated}, skipped: {summary.skipped}",
        flush=True,
    )
    print(
        f"Embedded {summary.files_uploaded} file(s) and "
        f"{summary.chunks_embedded} chunk(s).",
        flush=True,
    )

    finished_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{finished_at}] KB sync job completed successfully.", flush=True)
    return 0


def main() -> int:
    try:
        return run_sync()
    except Exception as exc:
        print(f"KB sync job failed: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
