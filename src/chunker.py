from __future__ import annotations


def _validate_chunk_params(max_tokens: int, overlap_tokens: int) -> None:
    if max_tokens <= 0:
        raise ValueError("max_tokens must be positive")
    if overlap_tokens < 0 or overlap_tokens >= max_tokens:
        raise ValueError("overlap_tokens must be in [0, max_tokens)")


def chunk_text(
    text: str,
    max_tokens: int = 500,
    overlap_tokens: int = 50,
) -> list[str]:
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

    _validate_chunk_params(max_tokens, overlap_tokens)

    token_count = len(text.split())
    if token_count == 0:
        return 0
    if token_count <= max_tokens:
        return 1

    step = max_tokens - overlap_tokens
    return 1 + (token_count - max_tokens + step - 1) // step
