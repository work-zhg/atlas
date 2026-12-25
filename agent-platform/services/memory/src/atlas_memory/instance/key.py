from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import Invalid

__all__ = ["FIELD_RE", "ScopeKey", "validate_fields"]

FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_VALUE_RE = re.compile(r"^[^\s,=/]{1,128}$")


def validate_fields(fields: list[str]) -> list[str]:
    if not fields:
        raise Invalid("关联主键至少要有一个字段")
    if len(fields) != len(set(fields)):
        raise Invalid("关联主键的字段名不能重复")
    for f in fields:
        if not FIELD_RE.match(f):
            raise Invalid(f"字段名 {f!r} 不合法：小写字母开头，只含小写字母、数字、下划线")
    return list(fields)


@dataclass(frozen=True)
class ScopeKey:
    values: dict[str, str]

    @classmethod
    def of(cls, fields: list[str], values: Mapping[str, str]) -> ScopeKey:
        if set(values) != set(fields):
            raise Invalid(
                f"关联主键的字段应为 {', '.join(fields)}", code="BAD_KEY", expected=list(fields)
            )
        return cls({f: _checked(f, str(values[f])) for f in fields})

    @classmethod
    def parse(cls, fields: list[str], raw: str) -> ScopeKey:
        values: dict[str, str] = {}
        for part in raw.split(","):
            name, sep, value = part.partition("=")
            if not sep or name in values:
                raise Invalid(
                    "关联主键写成 字段=值，多个字段用逗号分隔，例如 uid=…,project=…",
                    code="BAD_KEY",
                    expected=list(fields),
                )
            values[name] = value
        return cls.of(fields, values)

    def canonical(self) -> str:
        return ",".join(f"{f}={v}" for f, v in self.values.items())


def _checked(field: str, value: str) -> str:
    if not _VALUE_RE.match(value):
        raise Invalid(
            f"关联主键 {field} 的值不合法：1–128 个字符，不能含空白和 , = /", code="BAD_KEY"
        )
    return value
