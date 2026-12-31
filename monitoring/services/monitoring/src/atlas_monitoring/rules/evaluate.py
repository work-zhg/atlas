from __future__ import annotations

import math
import operator
from collections.abc import Mapping

from atlas_dataviews import Cell

from .syntax import Arith, Column, Compare, Logic, Node, Number, Text

__all__ = ["holds"]

_COMPARE = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}
_ARITH = {"+": operator.add, "-": operator.sub, "*": operator.mul}


def holds(node: Node, row: Mapping[str, Cell]) -> bool:
    match node:
        case Logic("and", left, right):
            return holds(left, row) and holds(right, row)
        case Logic(_, left, right):
            return holds(left, row) or holds(right, row)
        case Compare(op, left, right):
            return _compare(op, _value(left, row), _value(right, row))
    raise TypeError(f"不是条件：{node}")


def _compare(op: str, a: Cell, b: Cell) -> bool:
    if a is None or b is None or isinstance(a, str) is not isinstance(b, str):
        return False
    if op in ("==", "!="):
        return (a == b) is (op == "==")
    if isinstance(a, str) or isinstance(b, str):
        return False
    return bool(_COMPARE[op](a, b))


def _value(node: Node, row: Mapping[str, Cell]) -> Cell:
    match node:
        case Number(value) | Text(value):
            return value
        case Column(name):
            found = row.get(name)
            return None if isinstance(found, float) and math.isnan(found) else found
        case Arith(op, left, right):
            a, b = _value(left, row), _value(right, row)
            if a is None or b is None or isinstance(a, str) or isinstance(b, str):
                return None
            if op == "/":
                return a / b if b else None
            return float(_ARITH[op](a, b))
    return None
