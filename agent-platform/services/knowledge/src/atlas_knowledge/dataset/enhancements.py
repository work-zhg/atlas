"""库的入库增强开关：逐段加上下文、表格摘要。怎么增强在 segment/enhance.py。"""

from __future__ import annotations

from typing import Any, TypedDict

__all__ = ["DEFAULT_ENHANCEMENTS", "normalize_enhancements"]

DEFAULT_ENHANCEMENTS: dict[str, Any] = {
    "contextual": False,
    "table_summary": False,
    "table_summary_min_rows": 8,
}


class Enhancements(TypedDict):
    contextual: bool
    table_summary: bool
    table_summary_min_rows: int


def normalize_enhancements(raw: Any) -> Enhancements:
    cfg = {**DEFAULT_ENHANCEMENTS, **(raw if isinstance(raw, dict) else {})}
    return {
        "contextual": bool(cfg["contextual"]),
        "table_summary": bool(cfg["table_summary"]),
        "table_summary_min_rows": max(2, int(cfg["table_summary_min_rows"])),
    }
