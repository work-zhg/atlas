from __future__ import annotations

import json
import re
from collections.abc import Mapping
from functools import cache
from importlib import resources
from typing import Any, Protocol, Self

from .context import current_locale
from .languages import SOURCE_LOCALE

__all__ = [
    "Text",
    "Translate",
    "Versions",
    "clipped",
    "dump_all",
    "dump_text",
    "load_all",
    "load_text",
    "localize",
    "localize_all",
    "said",
    "words",
]

_SLOT = re.compile(r"\{(\w+)\}")
_ONE_FORM = frozenset({"zh", "ja", "ko", "vi", "th", "id"})
_COMMAS = {"zh": "、", "ja": "、"}
_COUNT = "count"
_COMMON = "common."
_BASE = "atlas_base"
_STORED = "$text"
_LOOKALIKE = "$kept"
_OURS = re.compile(r"atlas_[a-z_]+")


class Translate(Protocol):
    def __call__(self, key: str, /, **params: Any) -> Text: ...


def words(package: str) -> Translate:
    def t(key: str, /, **params: Any) -> Text:
        return Text(package, key, params)

    return t


class Text(str):
    package: str
    key: str
    params: Mapping[str, Any]

    def __new__(
        cls, package: str, key: str, params: Mapping[str, Any] | None = None, said: str = ""
    ) -> Self:
        kept = {name: _kept(value) for name, value in (params or {}).items()}
        found = _find(package, SOURCE_LOCALE, key, kept)
        self = super().__new__(cls, _fill(found, kept, SOURCE_LOCALE) if found else said or key)
        self.package = package
        self.key = key
        self.params = kept
        return self

    def __getnewargs__(self) -> tuple[str, str, Mapping[str, Any], str]:  # type: ignore[override]
        return self.package, self.key, self.params, str(self)

    def fill(self, **params: Any) -> Text:
        return Text(self.package, self.key, {**self.params, **params})

    def to(self, locale: str) -> str:
        found = _find(self.package, locale, self.key, self.params)
        return str(self) if found is None else _fill(found, self.params, locale)

    def dump(self) -> dict[str, Any]:
        return {
            "package": self.package,
            "key": self.key,
            "params": {name: _dumped(value) for name, value in self.params.items()},
            "said": str(self),
        }

    @staticmethod
    def load(saved: Mapping[str, Any]) -> Text:
        if "others" in saved:
            return Versions(saved["said"], saved["others"])
        params = {name: _loaded(value) for name, value in saved["params"].items()}
        return Text(saved["package"], saved["key"], params, saved["said"])


class Versions(Text):
    others: Mapping[str, str]

    def __new__(cls, words: str, others: Mapping[str, str]) -> Self:
        self = str.__new__(cls, words)
        self.package, self.key, self.params = "", "", {}
        self.others = dict(others)
        return self

    def __getnewargs__(self) -> tuple[str, Mapping[str, str]]:  # type: ignore[override]
        return str(self), self.others

    def fill(self, **params: Any) -> Text:
        return self

    def to(self, locale: str) -> str:
        return self.others.get(locale, str(self))

    def dump(self) -> dict[str, Any]:
        return {"said": str(self), "others": dict(self.others)}


def dump_text(text: str | None) -> dict[str, Any] | None:
    return text.dump() if isinstance(text, Text) else None


def load_text(saved: Mapping[str, Any] | None, plain: str | None) -> str | None:
    return Text.load(saved) if saved else plain


def said(exc: BaseException) -> str:
    words = getattr(exc, "message", None) or (exc.args[0] if len(exc.args) == 1 else None)
    return words if isinstance(words, Text) else str(exc)


def clipped(text: str, most: int) -> str:
    return text if isinstance(text, Text) else text[:most]


def dump_all(value: Any) -> Any:
    if isinstance(value, Text):
        return {_STORED: value.dump()}
    if isinstance(value, Mapping):
        kept = {k: dump_all(v) for k, v in value.items()}
        return {_STORED: {_LOOKALIKE: kept[_STORED]}} if kept.keys() == {_STORED} else kept
    return [dump_all(v) for v in value] if isinstance(value, list | tuple) else value


def load_all(value: Any) -> Any:
    if isinstance(value, Mapping):
        if value.keys() == {_STORED} and isinstance(value[_STORED], Mapping):
            saved = value[_STORED]
            if saved.keys() == {_LOOKALIKE}:
                return {_STORED: load_all(saved[_LOOKALIKE])}
            return Text.load(saved)
        return {k: load_all(v) for k, v in value.items()}
    return [load_all(v) for v in value] if isinstance(value, list) else value


def localize(text: str, locale: str | None = None) -> str:
    return text.to(locale or current_locale()) if isinstance(text, Text) else text


def localize_all(value: Any, locale: str | None = None) -> Any:
    if isinstance(value, Text):
        return localize(value, locale)
    if isinstance(value, Mapping):
        return {k: localize_all(v, locale) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [localize_all(v, locale) for v in value]
    return value


def _kept(value: Any) -> Any:
    if isinstance(value, Text | str | int | float) or value is None:
        return value
    if isinstance(value, list | tuple | set | frozenset):
        return [_kept(v) for v in value]
    return said(value) if isinstance(value, BaseException) else str(value)


def _dumped(value: Any) -> Any:
    if isinstance(value, Text):
        return value.dump()
    return [_dumped(v) for v in value] if isinstance(value, list) else value


def _loaded(value: Any) -> Any:
    if isinstance(value, Mapping):
        return Text.load(value)
    return [_loaded(v) for v in value] if isinstance(value, list) else value


def _fill(template: str, params: Mapping[str, Any], locale: str) -> str:
    def slot(found: re.Match[str]) -> str:
        name = found[1]
        if name not in params:
            return found[0]
        text = _shown(params[name], locale)
        return text.rstrip(".") if template.startswith(";", found.end()) else text

    return _SLOT.sub(slot, template)


def _shown(value: Any, locale: str) -> str:
    if isinstance(value, Text):
        return value.to(locale)
    if isinstance(value, list):
        comma = _COMMAS.get(_language(locale), ", ")
        return comma.join(_shown(v, locale) for v in value)
    return str(value)


def _language(locale: str) -> str:
    return locale.partition("-")[0]


def _form(locale: str, count: Any) -> str:
    if _language(locale) in _ONE_FORM:
        return "other"
    return "one" if count == 1 else "other"


def _find(package: str, locale: str, key: str, params: Mapping[str, Any]) -> str | None:
    book = _book(_BASE if key.startswith(_COMMON) else package, locale)
    if _COUNT in params:
        found = book.get(f"{key}_{_form(locale, params[_COUNT])}")
        if found is not None:
            return found
    return book.get(key)


@cache
def _book(package: str, locale: str) -> Mapping[str, str]:
    if not _OURS.fullmatch(package):
        return {}
    try:
        file = resources.files(package).joinpath("locales", f"{locale}.json")
    except ModuleNotFoundError:
        return {}
    return dict(json.loads(file.read_text(encoding="utf-8"))) if file.is_file() else {}
