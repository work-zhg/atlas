from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .explain import explain
from .i18n import t
from .types import TypeMismatch, ValueType

__all__ = ["ConfigKey", "ConfigScope"]


class ConfigScope(StrEnum):
    SYSTEM = "system"
    TENANT = "tenant"


NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,127}$")


@dataclass(frozen=True, init=False)
class ConfigKey[T]:
    name: str
    type: ValueType
    default: T
    description: str = field(default="")
    scope: ConfigScope = field(default=ConfigScope.SYSTEM)
    restart: bool = field(default=False)
    secret: bool = field(default=False)
    check: Callable[[Any], Any] | None = field(default=None, compare=False, repr=False)

    def __init__(
        self,
        name: str,
        annotation: Any,
        *,
        default: T,
        description: str = "",
        scope: ConfigScope = ConfigScope.SYSTEM,
        restart: bool = False,
        secret: bool = False,
        check: Callable[[Any], Any] | None = None,
    ) -> None:
        if not NAME.match(name):
            raise ValueError(f"配置名只能用小写字母、数字、点、下划线和连字符：{name!r}")
        value_type = ValueType.of(annotation)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "type", value_type)
        object.__setattr__(self, "default", value_type.validate(default))
        object.__setattr__(self, "description", description)
        object.__setattr__(self, "scope", ConfigScope(scope))
        object.__setattr__(self, "restart", restart)
        object.__setattr__(self, "secret", secret)
        object.__setattr__(self, "check", check)

    def check_value(self, value: Any) -> Any:
        value = self.type.validate(value)
        if self.check is None:
            return value
        try:
            checked = self.check(value)
        except Exception as exc:
            raise TypeMismatch(
                t(
                    "config.notAllowed",
                    name=self.name,
                    value=repr(value),
                    problem=explain(exc),
                )
            ) from exc
        return value if checked is None else checked
