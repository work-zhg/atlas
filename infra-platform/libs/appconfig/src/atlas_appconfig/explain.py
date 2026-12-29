from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from atlas_base import joined, said

from .i18n import t

__all__ = ["explain"]

_TEXT = {
    "greater_than": t("value.above"),
    "greater_than_equal": t("value.atLeast"),
    "less_than": t("value.below"),
    "less_than_equal": t("value.atMost"),
    "multiple_of": t("value.multipleOf"),
    "string_too_short": t("value.minLength"),
    "string_too_long": t("value.maxLength"),
    "too_short": t("value.minItems"),
    "too_long": t("value.maxItems"),
    "finite_number": t("value.finite"),
    "string_pattern_mismatch": t("value.pattern"),
    "int_from_float": t("value.integer"),
    "missing": t("value.required"),
}


def explain(exc: Exception) -> str:
    errors = getattr(exc, "errors", None)
    if not callable(errors):
        return said(exc)
    return joined(dict.fromkeys(_one(e) for e in errors()))


def _one(error: Mapping[str, Any]) -> str:
    text: str
    kind, context = str(error.get("type")), error.get("ctx") or {}
    if kind == "literal_error":
        options = str(context.get("expected", "")).replace("'", "").replace(" or ", ", ")
        text = t("value.oneOf", options=options.split(", "))
    elif kind == "value_error" and isinstance(context.get("error"), Exception):
        text = said(context["error"])
    elif kind in _TEXT:
        text = _TEXT[kind].fill(**context)
    else:
        text = t("value.wrongType")
    at = next((part for part in error.get("loc", ()) if isinstance(part, int)), None)
    return text if at is None else t("value.atPosition", position=at + 1, problem=text)
