from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

__all__ = ["LOCALES", "LOCALE_HEADER", "SOURCE_LOCALE", "match_locale"]

LOCALE_HEADER = "Accept-Language"
SOURCE_LOCALE = "zh-CN"
LOCALES: Mapping[str, str] = MappingProxyType({"zh-CN": "简体中文", "en-US": "English"})

_BY_LANGUAGE = {code.partition("-")[0].lower(): code for code in reversed(tuple(LOCALES))}
_EXACT = {code.lower(): code for code in LOCALES}


def match_locale(header: str | None) -> str | None:
    wanted: list[tuple[float, int, str]] = []
    for order, item in enumerate((header or "").split(",")):
        tag, _, rest = item.strip().partition(";")
        name, _, value = rest.strip().partition("=")
        try:
            weight = float(value) if name.strip() == "q" else 1.0
        except ValueError:
            weight = 0.0
        if tag and weight > 0:
            wanted.append((-weight, order, tag.strip().lower()))
    for _, _, tag in sorted(wanted):
        found = _EXACT.get(tag) or _BY_LANGUAGE.get(tag.partition("-")[0])
        if found:
            return found
    return None
