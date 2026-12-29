from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from functools import reduce
from typing import Any

from .i18n import t
from .languages import LOCALES, SOURCE_LOCALE
from .texts import Text, Versions

__all__ = ["heard", "joined", "lined", "listed", "spelled"]


def joined(parts: Iterable[str]) -> str:
    return _chained(parts, lambda first, second: t("common.both", first=first, second=second))


def listed(parts: Iterable[str]) -> str:
    return _chained(parts, lambda first, second: t("common.listed", first=first, second=second))


def lined(parts: Iterable[str]) -> str:
    return _chained(parts, lambda first, second: t("common.lines", first=first, second=second))


def _chained(parts: Iterable[str], add: Callable[[str, str], str]) -> str:
    items = list(parts)
    return reduce(add, items) if items else ""


def spelled(**fields: str | None) -> dict[str, dict[str, str]]:
    texts = {name: said for name, said in fields.items() if isinstance(said, Text)}
    others = (locale for locale in LOCALES if locale != SOURCE_LOCALE)
    return {locale: {name: said.to(locale) for name, said in texts.items()} for locale in others}


def heard(answer: Mapping[str, Any], name: str) -> str:
    words = str(answer.get(name) or "")
    translations = answer.get("translations")
    if not words or not isinstance(translations, Mapping):
        return words
    others = {
        locale: str(fields[name])
        for locale, fields in translations.items()
        if locale in LOCALES and isinstance(fields, Mapping) and fields.get(name)
    }
    return Versions(words, others) if others else words
