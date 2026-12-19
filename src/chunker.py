"""Hàm chia chunk theo token khoảng trắng mô phỏng Gemini File Search."""

from __future__ import annotations


def _validate_chunk_params(max_tokens: int, overlap_tokens: int) -> None:
    """Kiểm tra tính hợp lệ của giới hạn token và độ chồng lấp (overlap)."""
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    if overlap_tokens < 0 or overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be in [0, max_tokens)")


def chunk_text(
    text: str,
    max_tokens: int = 500,
    overlap_tokens: int = 50,
) -> list[str]:
    """Chia văn bản thành các chunk chồng lấp theo token khoảng trắng.

    Mô phỏng chiến lược `white_space_config` của Gemini File Search.
    """
    _validate_chunk_params(max_tokens, overlap_tokens)

    tokens = text.split()
    if not tokens:
        return []

    step = max_tokens - overlap_tokens
    chunks: list[str] = []
    start = 0

    while start < len(tokens):
        end = start + max_tokens
        chunks.append(" ".join(tokens[start:end]))
        if end >= len(tokens):
            break
        start += step

    return chunks


def count_chunks(
    text: str,
    max_tokens: int = 500,
    overlap_tokens: int = 50,
) -> int:
    """Tính chính xác số lượng chunk bằng công thức O(1) (không nối chuỗi trung gian)."""
    _validate_chunk_params(max_tokens, overlap_tokens)

    token_count = len(text.split())
    if token_count == 0:
        return 0
    if token_count <= max_tokens:
        return 1

    step = max_tokens - overlap_tokens
    return 1 + (token_count - max_tokens + step - 1) // step
