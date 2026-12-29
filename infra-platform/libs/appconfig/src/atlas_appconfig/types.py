from __future__ import annotations

import types
import typing
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .i18n import t

__all__ = ["TypeMismatch", "ValueKind", "ValueType"]


class TypeMismatch(TypeError):
    pass


class ValueKind(StrEnum):
    STRING = "string"
    INT = "int"
    FLOAT = "float"
    BOOL = "bool"
    LIST = "list"
    MAP = "map"

    @property
    def scalar(self) -> bool:
        return self not in (ValueKind.LIST, ValueKind.MAP)


_SCALARS: dict[Any, ValueKind] = {
    str: ValueKind.STRING,
    int: ValueKind.INT,
    float: ValueKind.FLOAT,
    bool: ValueKind.BOOL,
}


@dataclass(frozen=True)
class ValueType:
    kind: ValueKind
    element: ValueKind | None = None

    def __post_init__(self) -> None:
        if self.kind.scalar and self.element is not None:
            raise ValueError(f"{self.kind} 没有元素类型")
        if not self.kind.scalar and (self.element is None or not self.element.scalar):
            raise ValueError(f"{self.kind} 的元素只能是基本类型")

    @classmethod
    def of(cls, annotation: Any) -> ValueType:
        if annotation in _SCALARS:
            return cls(_SCALARS[annotation])
        origin, args = typing.get_origin(annotation), typing.get_args(annotation)
        if origin is list and len(args) == 1 and args[0] in _SCALARS:
            return cls(ValueKind.LIST, _SCALARS[args[0]])
        if origin is dict and len(args) == 2 and args[0] is str and args[1] in _SCALARS:
            return cls(ValueKind.MAP, _SCALARS[args[1]])
        if origin in (typing.Union, types.UnionType):
            raise TypeError(f"配置类型不能是联合类型：{annotation!r}（空值表示用默认值）")
        raise TypeError(
            f"不支持的配置类型 {annotation!r}：只能是 str、int、float、bool、list[T]、dict[str, T]"
        )

    def describe(self) -> str:
        return (
            self.kind.value if self.element is None else f"{self.kind.value}<{self.element.value}>"
        )

    def validate(self, value: Any) -> Any:
        if self.kind is ValueKind.LIST:
            if not isinstance(value, list):
                raise TypeMismatch(
                    t(
                        "value.list",
                        expected=self.describe(),
                        actual=type(value).__name__,
                    )
                )
            return [_scalar(self.element, v, where=f"[{i}]") for i, v in enumerate(value)]  # type: ignore[arg-type]
        if self.kind is ValueKind.MAP:
            if not isinstance(value, dict):
                raise TypeMismatch(
                    t(
                        "value.map",
                        expected=self.describe(),
                        actual=type(value).__name__,
                    )
                )
            out = {}
            for k, v in value.items():
                if not isinstance(k, str):
                    raise TypeMismatch(t("value.mapKeys", name=repr(k)))
                out[k] = _scalar(self.element, v, where=f"[{k!r}]")  # type: ignore[arg-type]
            return out
        return _scalar(self.kind, value, where="")


def _scalar(kind: ValueKind, value: Any, *, where: str) -> Any:
    if value is None:
        raise TypeMismatch(t("value.empty", where=where))
    if kind is ValueKind.BOOL:
        ok = isinstance(value, bool)
    elif kind is ValueKind.INT:
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif kind is ValueKind.FLOAT:
        ok = isinstance(value, int | float) and not isinstance(value, bool)
        if ok:
            value = float(value)
    else:
        ok = isinstance(value, str)
    if not ok:
        raise TypeMismatch(
            t(
                "value.expected",
                where=where,
                expected=kind.value,
                actual=type(value).__name__,
                value=repr(value),
            )
        )
    return value
