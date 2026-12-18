from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:

    api_key: str
    gemini_model: str
    file_search_store_name: str
    file_search_store_display_name: str
    zendesk_base_url: str
    min_articles: int
    max_articles: int
    articles_dir: Path
    state_file: Path
    chunk_max_tokens: int
    chunk_overlap_tokens: int

    def __post_init__(self) -> None:
        if self.min_articles <= 0:
            raise ValueError("MIN_ARTICLES must be positive")
        if self.max_articles < self.min_articles:
            raise ValueError("MAX_ARTICLES must be >= MIN_ARTICLES")
        if self.chunk_max_tokens <= 0:
            raise ValueError("CHUNK_MAX_TOKENS must be positive")
        if self.chunk_overlap_tokens < 0 or self.chunk_overlap_tokens >= self.chunk_max_tokens:
            raise ValueError("CHUNK_OVERLAP_TOKENS must be in [0, CHUNK_MAX_TOKENS)")

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> "Settings":
        load_dotenv(dotenv_path=env_file, override=False)

        api_key = (os.getenv("API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
        zendesk_base_url = os.getenv(
            "ZENDESK_BASE_URL", "https://support.optisigns.com"
        ).rstrip("/")

        return cls(
            api_key=api_key,
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip(),
            file_search_store_name=os.getenv("FILE_SEARCH_STORE_NAME", "").strip(),
            file_search_store_display_name=os.getenv(
                "FILE_SEARCH_STORE_DISPLAY_NAME", "kb-sync-store"
            ).strip(),
            zendesk_base_url=zendesk_base_url,
            min_articles=int(os.getenv("MIN_ARTICLES", "30")),
            max_articles=int(os.getenv("MAX_ARTICLES", "50")),
            articles_dir=Path(os.getenv("ARTICLES_DIR", "articles")),
            state_file=Path(os.getenv("STATE_FILE", "state.json")),
            chunk_max_tokens=int(os.getenv("CHUNK_MAX_TOKENS", "500")),
            chunk_overlap_tokens=int(os.getenv("CHUNK_OVERLAP_TOKENS", "50")),
        )
