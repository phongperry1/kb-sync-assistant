"""Công cụ CLI truy vấn trợ lý OptiBot Gemini dựa trên File Search Store."""

from __future__ import annotations

import sys

from src.config import Settings
from src.vector_store import ask_assistant, create_client, get_or_create_store


def main() -> None:
    """Chạy 1 câu hỏi truy xuất tri thức từ File Search Store đã được index."""
    # Dùng câu hỏi kiểm tra mặc định nếu không truyền tham số dòng lệnh
    question = " ".join(sys.argv[1:]).strip() or "How do I add a YouTube video?"
    settings = Settings.from_env()
    client = create_client(settings.api_key)
    # Báo lỗi ngay thay vì tự tạo store rỗng khi người dùng chạy hỏi đáp
    store = get_or_create_store(
        client,
        store_name=settings.file_search_store_name,
        display_name=settings.file_search_store_display_name,
        create_if_missing=False,
    )
    store_name = store.name or ""

    print(f"Model: {settings.gemini_model}", flush=True)
    print(f"Store: {store_name}", flush=True)
    print(f"Question: {question}", flush=True)
    print("Querying Gemini File Search...", flush=True)

    answer, retrieved_docs = ask_assistant(
        client=client,
        model=settings.gemini_model,
        store_name=store_name,
        question=question,
    )

    print("\n" + answer, flush=True)
    if retrieved_docs:
        print("\nRetrieved Grounding Docs:", ", ".join(retrieved_docs), flush=True)


if __name__ == "__main__":
    main()
