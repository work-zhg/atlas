from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["explain"]

_TEXT = {
    "greater_than": "必须大于 {gt}",
    "greater_than_equal": "不能小于 {ge}",
    "less_than": "必须小于 {lt}",
    "less_than_equal": "不能大于 {le}",
    "multiple_of": "必须是 {multiple_of} 的倍数",
    "string_too_short": "至少 {min_length} 个字符",
    "string_too_long": "最多 {max_length} 个字符",
    "too_short": "至少 {min_length} 项",
    "too_long": "最多 {max_length} 项",
    "finite_number": "必须是有限的数",
    "string_pattern_mismatch": "格式不正确",
    "int_from_float": "必须是整数",
    "missing": "不能为空",
}


def explain(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if not callable(errors):
        return str(exc)
    return "；".join(dict.fromkeys(_one(e) for e in errors()))


def _one(error: Mapping[str, Any]) -> str:
    kind, context = str(error.get("type")), error.get("ctx") or {}
    if kind == "literal_error":
        options = str(context.get("expected", "")).replace("'", "").replace(" or ", "、")
        text = f"只能是 {options.replace(', ', '、')}"
    elif kind == "value_error" and "error" in context:
        text = str(context["error"])
    elif kind in _TEXT:
        text = _TEXT[kind].format_map(context)
    else:
        text = "类型或格式不正确"
    at = next((part for part in error.get("loc", ()) if isinstance(part, int)), None)
    return text if at is None else f"第 {at + 1} 项{text}"
