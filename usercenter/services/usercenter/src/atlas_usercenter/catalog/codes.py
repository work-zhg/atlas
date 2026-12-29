from __future__ import annotations

import re
from collections.abc import Mapping

from atlas_base import LOCALES, SOURCE_LOCALE
from atlas_base import spelled as spelled_fields

from ..common import require_text
from ..errors import Invalid
from ..i18n import t

__all__ = [
    "MENU_CODE_RE",
    "MENU_PATH_RE",
    "app_code",
    "data_code",
    "describe",
    "home_url",
    "op_code",
    "op_text",
    "role_code",
    "spelled",
    "translations",
]

type Names = dict[str, dict[str, str]]


OP_CODE_RE = re.compile(r"^[a-z][a-z0-9_]*:[a-z][a-z0-9_]*$")
APP_CODE_RE = re.compile(r"^[a-z][a-z0-9-]{1,31}$")
HOME_URL_RE = re.compile(r"^(/(?![/\\])\S*|https?://\S+)$")
MENU_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
MENU_PATH_RE = re.compile(r"^/[\w\-/]*$")
ROLE_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,31}$")
DATA_CODE_RE = re.compile(r"^[A-Z][A-Za-z0-9]{1,31}$")


def op_text(module: str, name: str) -> tuple[str, str]:
    return require_text(module, "module", t("operation.module"), 32), require_text(
        name, "name", t("operation.name"), 64
    )


def op_code(code: str | None) -> str:
    code = (code or "").strip()
    if not OP_CODE_RE.match(code) or len(code) > 64:
        raise Invalid("OP_CODE_INVALID", t("operation.codeFormat"), field="code")
    return code


def role_code(code: str | None) -> str:
    code = (code or "").strip()
    if not ROLE_CODE_RE.match(code):
        raise Invalid(
            "VALIDATION_FAILED",
            t("role.codeFormat"),
            field="code",
        )
    return code


def data_code(code: str | None) -> str:
    code = (code or "").strip()
    if not DATA_CODE_RE.match(code):
        raise Invalid("VALIDATION_FAILED", t("dataType.codeFormat"), field="code")
    return code


def app_code(code: str | None) -> str | None:
    code = (code or "").strip() or None
    if code is not None and not APP_CODE_RE.match(code):
        raise Invalid(
            "APP_CODE_INVALID",
            t("app.codeFormat"),
            field="code",
        )
    return code


def home_url(url: str | None) -> str | None:
    url = (url or "").strip() or None
    if url is not None and (len(url) > 500 or not HOME_URL_RE.match(url)):
        raise Invalid(
            "APP_HOME_URL_INVALID",
            t("app.homeUrlFormat"),
            field="home_url",
        )
    return url


def spelled(item: object, *fields: str) -> Names:
    return spelled_fields(**{f: getattr(item, f) for f in fields})


def translations(raw: Mapping[str, Mapping[str, str]] | None, *fields: str) -> Names | None:
    out: Names = {}
    for locale, said in (raw or {}).items():
        if locale == SOURCE_LOCALE or locale not in LOCALES:
            raise Invalid(
                "VALIDATION_FAILED",
                t("catalog.unknownLocale", locale=locale),
                field="translations",
            )
        kept = {f: text[:300] for f in fields if (text := (said.get(f) or "").strip())}
        if kept:
            out[locale] = kept
    return out or None


def describe(text: str | None) -> str | None:
    return (text or "").strip()[:200] or None
