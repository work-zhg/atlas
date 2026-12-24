"""用一行数算条件成不成立：试运行时看现在会响几条，恢复时核对是不是真的回到了上限以下。

和 PromQL 的算法一致：除数是 0、缺了某个值，这一个比较就不成立（`!=` 也一样）。
"""

from __future__ import annotations

import math
import operator
from collections.abc import Mapping

from .syntax import Arith, Column, Compare, Logic, Node, Number

__all__ = ["holds"]

_COMPARE = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
}
_ARITH = {"+": operator.add, "-": operator.sub, "*": operator.mul}


def holds(node: Node, row: Mapping[str, float | None]) -> bool:
    match node:
        case Logic("and", left, right):
            return holds(left, row) and holds(right, row)
        case Logic(_, left, right):
            return holds(left, row) or holds(right, row)
        case Compare(op, left, right):
            a, b = _value(left, row), _value(right, row)
            return a is not None and b is not None and bool(_COMPARE[op](a, b))
    raise TypeError(f"不是条件：{node}")  # parse 保证最外层是条件


def _value(node: Node, row: Mapping[str, float | None]) -> float | None:
    match node:
        case Number(value):
            return value
        case Column(name):
            number = row.get(name)
            return None if number is None or math.isnan(number) else number
        case Arith(op, left, right):
            a, b = _value(left, row), _value(right, row)
            if a is None or b is None:
                return None
            if op == "/":
                return a / b if b else None
            return float(_ARITH[op](a, b))
    return None
