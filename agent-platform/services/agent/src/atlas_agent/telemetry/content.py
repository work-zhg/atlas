from __future__ import annotations

import json
import re
from typing import Any

__all__ = ["allows", "level", "redact", "render"]

_ORDER = {"off": 0, "io": 1, "full": 2}

_SECRETS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
        "[REDACTED PRIVATE KEY]",
    ),
    (re.compile(r"\b(sk|pk)-[A-Za-z0-9_\-]{16,}"), r"\1-[REDACTED]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AKIA[REDACTED]"),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=\-]{16,}"), r"\1 [REDACTED]"),
    (
        re.compile(
            r"(?i)\b([A-Za-z0-9_]*(?:api[_-]?key|secret|password|passwd|token)[A-Za-z0-9_]*)"
            r"(\s*[:=]\s*)([\"']?)[^\s\"',;]{8,}\3"
        ),
        r"\1\2\3[REDACTED]\3",
    ),
)


def level() -> str:
    try:
        from ..settings import get_settings

        return get_settings().otel_capture_content
    except Exception:
        return "off"


def allows(needed: str) -> bool:
    return _ORDER.get(level(), 0) >= _ORDER[needed]


def redact(text: str) -> str:
    for pattern, replacement in _SECRETS:
        text = pattern.sub(replacement, text)
    return text


def render(value: Any, needed: str) -> str | None:
    if not allows(needed) or value is None:
        return None
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            text = str(value)
    text = redact(text)
    limit = _max_chars()
    if len(text) > limit:
        text = f"{text[:limit]}…[truncated {len(text) - limit} chars]"
    return text


def _max_chars() -> int:
    try:
        from ..settings import get_settings

        return get_settings().otel_content_max_chars
    except Exception:
        return 32_768
