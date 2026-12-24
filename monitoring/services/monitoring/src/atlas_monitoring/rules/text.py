"""条件翻成中文：`model_cost > 8000 and …` → 「模型费用 > 8,000 元 且 …」。

单位跟着算：元 ÷ 次 = 元/次；同单位相除没有单位。数字的单位取自比较的另一边。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .syntax import Arith, Column, Compare, Logic, Node, Number

__all__ = ["ValueName", "amount", "to_text"]

_COMPARE = {">=": "≥", "<=": "≤", "==": "=", "!=": "≠"}
_ARITH = {"*": "×", "/": "÷"}
#: 越大结合得越紧；比外层松的要加括号，不然中文和算的不是一回事
_TIGHT = {"or": 1, "and": 2, "+": 4, "-": 4, "*": 5, "/": 5}


@dataclass(frozen=True)
class ValueName:
    name: str
    unit: str = ""


def amount(value: float, unit: str = "") -> str:
    """8030.0 → 「8,030 元」。最多留 4 位小数，小数点后没用的 0 不写。"""
    text = f"{value:,.4f}".rstrip("0").rstrip(".")
    text = "0" if text in ("-0", "") else text
    return f"{text} {unit}" if unit else text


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
            return f"{a} {_COMPARE.get(op, op)} {b}"
        case Logic(op, left, right):
            word = "且" if op == "and" else "或"
            return f"{_inner(left, op, names)} {word} {_inner(right, op, names)}"
        case Arith(op, left, right):
            # 减号、除号右边同级的也要括：a - (b - c)
            sides = _inner(left, op, names), _inner(right, op, names, strict=op in "-/")
            return f"{sides[0]} {_ARITH.get(op, op)} {sides[1]}"


def _inner(node: Node, outer: str, names: Mapping[str, ValueName], *, strict: bool = False) -> str:
    text = _say(node, names, "")
    if not isinstance(node, Arith | Logic):
        return text
    mine, around = _TIGHT[node.op], _TIGHT[outer]
    return f"（{text}）" if mine < around or (strict and mine == around) else text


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
