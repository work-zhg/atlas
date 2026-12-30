from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from ..i18n import t
from .syntax import Arith, Column, Compare, Logic, Node, Number

__all__ = ["ValueName", "amount", "to_text"]

_COMPARE = {">=": "≥", "<=": "≤", "==": "=", "!=": "≠"}
_ARITH = {"*": "×", "/": "÷"}
_TIGHT = {"or": 1, "and": 2, "+": 4, "-": 4, "*": 5, "/": 5}


@dataclass(frozen=True)
class ValueName:
    name: str
    unit: str = ""


def amount(value: float, unit: str = "", digits: int = 0) -> str:
    text = f"{value:,.4f}".rstrip("0").rstrip(".")
    text = "0" if text in ("-0", "") else text
    whole, dot, rest = text.partition(".")
    text = f"{whole}.{rest:0<{digits}}" if dot else whole
    return f"{text}{'' if unit == '%' else ' '}{unit}" if unit else text


def to_text(node: Node, names: Mapping[str, ValueName]) -> str:
    return _say(node, names, "")


def _say(node: Node, names: Mapping[str, ValueName], unit: str) -> str:
    match node:
        case Number(value):
            return amount(value, unit)
        case Column(name):
            return names[name].name if name in names else name
        case Compare(op, left, right):
            a = _say(left, names, _unit(right, names) if isinstance(left, Number) else "")
            b = _say(right, names, _unit(left, names) if isinstance(right, Number) else "")
            return _pair(a, _COMPARE.get(op, op), b)
        case Logic(op, left, right):
            sides = _inner(left, op, names), _inner(right, op, names)
            word = t("condition.and") if op == "and" else t("condition.or")
            return _pair(sides[0], word, sides[1])
        case Arith(op, left, right):
            sides = _inner(left, op, names), _inner(right, op, names, strict=op in "-/")
            return _pair(sides[0], _ARITH.get(op, op), sides[1])


def _pair(left: str, sign: str, right: str) -> str:
    return t("condition.pair", left=left, sign=sign, right=right)


def _inner(node: Node, outer: str, names: Mapping[str, ValueName], *, strict: bool = False) -> str:
    text = _say(node, names, "")
    if not isinstance(node, Arith | Logic):
        return text
    mine, around = _TIGHT[node.op], _TIGHT[outer]
    if mine < around or (strict and mine == around):
        return t("condition.grouped", inner=text)
    return text


def _unit(node: Node, names: Mapping[str, ValueName]) -> str:
    match node:
        case Column(name):
            return names[name].unit if name in names else ""
        case Arith(op, left, right):
            a, b = _unit(left, names), _unit(right, names)
            if op == "/":
                return "" if a == b else f"{a}/{b}" if a and b else a
            return a or b
    return ""
