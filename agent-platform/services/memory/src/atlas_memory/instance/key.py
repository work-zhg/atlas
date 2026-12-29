from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import Invalid
from ..i18n import t

__all__ = ["FIELD_RE", "ScopeKey", "validate_fields"]

FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_VALUE_RE = re.compile(r"^[^\s,=/]{1,128}$")


def validate_fields(fields: list[str]) -> list[str]:
    if not fields:
        raise Invalid(t("key.noFields"))
    if len(fields) != len(set(fields)):
        raise Invalid(t("key.duplicateFields"))
    for f in fields:
        if not FIELD_RE.match(f):
            raise Invalid(t("key.badField", f=repr(f)))
    return list(fields)


@dataclass(frozen=True)
class ScopeKey:
    values: dict[str, str]

    @classmethod
    def of(cls, fields: list[str], values: Mapping[str, str]) -> ScopeKey:
        if set(values) != set(fields):
            raise Invalid(
                t("key.wrongFields", fields=list(fields)), code="BAD_KEY", expected=list(fields)
            )
        return cls({f: _checked(f, str(values[f])) for f in fields})

    @classmethod
    def parse(cls, fields: list[str], raw: str) -> ScopeKey:
        values: dict[str, str] = {}
        for part in raw.split(","):
            name, sep, value = part.partition("=")
            if not sep or name in values:
                raise Invalid(
                    t("key.format"),
                    code="BAD_KEY",
                    expected=list(fields),
                )
            values[name] = value
        return cls.of(fields, values)

    def canonical(self) -> str:
        return ",".join(f"{f}={v}" for f, v in self.values.items())


def _checked(field: str, value: str) -> str:
    if not _VALUE_RE.match(value):
        raise Invalid(t("key.badValue", field=field), code="BAD_KEY")
    return value
