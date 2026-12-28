from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

__all__ = ["PATH_SEP", "Document", "path_text", "text_hash"]

PATH_SEP = " > "


def path_text(path: list[str] | None) -> str:
    return PATH_SEP.join(path or [])


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class Document:
    page_content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    children: list[Document] | None = None
    vector: list[float] | None = None
    keywords: list[str] | None = None
    similarity: float | None = None
