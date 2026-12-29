from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Any

from atlas_base import Text, localize

from .i18n import t

__all__ = ["said_fields"]

_NOT_A_NUMBER = t("field.notNumber")
_NOT_AN_INTEGER = t("field.notInteger")
_NOT_A_BOOL = t("field.notBool")
_NOT_TEXT = t("field.notText")
_NOT_A_TIME = t("field.notTime")
_NOT_A_UUID = t("field.notId")
_NOT_A_URL = t("field.notUrl")
_NOT_AN_OBJECT = t("field.notObject")
_NOT_A_LIST = t("field.notList")
_NOT_JSON = t("field.notJson")
_NOT_LISTED = t("field.notListed")

_SAID: Mapping[str, Text] = MappingProxyType(
    {
        "missing": t("field.required"),
        "extra_forbidden": t("field.unknown"),
        "none_required": t("field.mustBeEmpty"),
        "string_too_short": t("field.tooShort"),
        "string_too_long": t("field.tooLong"),
        "string_pattern_mismatch": t("field.badFormat"),
        "too_short": t("field.tooFewItems"),
        "too_long": t("field.tooManyItems"),
        "greater_than": t("field.mustBeGreater"),
        "greater_than_equal": t("field.tooSmall"),
        "less_than": t("field.mustBeLess"),
        "less_than_equal": t("field.tooLarge"),
        "multiple_of": t("field.notMultiple"),
        "finite_number": _NOT_A_NUMBER,
        "enum": _NOT_LISTED,
        "literal_error": _NOT_LISTED,
        "string_type": _NOT_TEXT,
        "int_type": _NOT_AN_INTEGER,
        "int_parsing": _NOT_AN_INTEGER,
        "int_from_float": _NOT_AN_INTEGER,
        "float_type": _NOT_A_NUMBER,
        "float_parsing": _NOT_A_NUMBER,
        "decimal_type": _NOT_A_NUMBER,
        "decimal_parsing": _NOT_A_NUMBER,
        "bool_type": _NOT_A_BOOL,
        "bool_parsing": _NOT_A_BOOL,
        "date_type": _NOT_A_TIME,
        "date_parsing": _NOT_A_TIME,
        "date_from_datetime_parsing": _NOT_A_TIME,
        "datetime_type": _NOT_A_TIME,
        "datetime_parsing": _NOT_A_TIME,
        "datetime_from_date_parsing": _NOT_A_TIME,
        "time_type": _NOT_A_TIME,
        "time_parsing": _NOT_A_TIME,
        "timezone_aware": t("field.noTimezone"),
        "uuid_type": _NOT_A_UUID,
        "uuid_parsing": _NOT_A_UUID,
        "url_type": _NOT_A_URL,
        "url_parsing": _NOT_A_URL,
        "url_scheme": _NOT_A_URL,
        "dict_type": _NOT_AN_OBJECT,
        "model_type": _NOT_AN_OBJECT,
        "model_attributes_type": _NOT_AN_OBJECT,
        "list_type": _NOT_A_LIST,
        "tuple_type": _NOT_A_LIST,
        "set_type": _NOT_A_LIST,
        "json_invalid": _NOT_JSON,
        "json_type": _NOT_JSON,
        "union_tag_invalid": t("field.unknownType"),
        "union_tag_not_found": t("field.typeMissing"),
    }
)

_CHOICES = ("expected", "expected_tags")
_BETWEEN = re.compile(r", | or ")


def said_fields(errors: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [{"loc": e.get("loc"), "msg": _said(e), "type": e.get("type")} for e in errors]


def _said(error: Mapping[str, Any]) -> str:
    context = error.get("ctx") or {}
    raised = context.get("error")
    if isinstance(raised, Exception):
        first = raised.args[0] if raised.args else ""
        return localize(first if isinstance(first, str) else str(raised))
    known = _SAID.get(str(error.get("type")))
    if known is None:
        return str(error.get("msg") or "")
    listed = {k: _BETWEEN.split(str(context[k])) for k in _CHOICES if k in context}
    return localize(known.fill(**{**context, **listed}))
