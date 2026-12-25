from __future__ import annotations

__all__ = ["ASCII_CHARS_PER_TOKEN", "WIDE_CHARS_PER_TOKEN", "chars_for", "estimate_text", "weigh"]

ASCII_CHARS_PER_TOKEN = 2.5
WIDE_CHARS_PER_TOKEN = 1.25


def weigh(text: str, *, ascii_chars: float = ASCII_CHARS_PER_TOKEN) -> float:
    if text.isascii():
        return len(text) / ascii_chars
    narrow = len(text.encode("ascii", "ignore"))
    return narrow / ascii_chars + (len(text) - narrow) / WIDE_CHARS_PER_TOKEN


def estimate_text(text: str) -> int:
    return int(weigh(text))


def chars_for(text: str, tokens: int, *, ascii_chars: float = ASCII_CHARS_PER_TOKEN) -> int:
    if text.isascii():
        return int(tokens * ascii_chars)
    return int(tokens * len(text) / weigh(text, ascii_chars=ascii_chars))
