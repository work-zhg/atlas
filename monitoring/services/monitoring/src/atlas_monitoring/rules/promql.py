from __future__ import annotations

import json
import re

from .syntax import Arith, Column, Compare, ExpressionError, Logic, Node, Number, Text, columns_of

__all__ = ["VALUE", "alert_expression"]

VALUE = "value"
_MARK = "atlas_hit"
_FLIPPED = {">": "<", ">=": "<=", "<": ">", "<=": ">=", "==": "==", "!=": "!="}


def alert_expression(node: Node, query: str) -> str:
    asked = f"({query.strip()}\n)"
    match node:
        case Compare(op, Column(name), Number() as limit) if name == VALUE:
            return f"{asked} {op} {_number(limit.value)}"
        case Compare(op, Number() as limit, Column(name)) if name == VALUE:
            return f"{asked} {_FLIPPED[op]} {_number(limit.value)}"
    return f"{asked} and ({_series(node, asked)})"


def _series(node: Node, asked: str) -> str:
    match node:
        case Logic(op, left, right):
            return f"({_series(left, asked)}) {op} ({_series(right, asked)})"
        case Compare(op, Column(label), Text(value)) | Compare(op, Text(value), Column(label)):
            return _labelled(asked, label, op, value)
        case Compare(op, left, right):
            return f"({_amount(left, asked)}) {op} ({_amount(right, asked)})"
    raise TypeError(f"不是条件：{node}")


def _labelled(asked: str, label: str, op: str, value: str) -> str:
    wanted = json.dumps(re.escape(value), ensure_ascii=False)
    marked = f'label_replace({asked}, "{_MARK}", "1", "{label}", {wanted})'
    mark = f'label_replace(vector(1), "{_MARK}", "1", "", "")'
    keep = "and" if op == "==" else "unless"
    return f"max without ({_MARK}) ({marked} {keep} on ({_MARK}) {mark})"


def _amount(node: Node, asked: str) -> str:
    match node:
        case Number(value):
            return _number(value)
        case Column(name) if name == VALUE:
            return asked
        case Arith(op, left, right):
            by = _amount(right, asked)
            if op == "/" and any(columns_of(right)):
                by = f"({by}) != 0"
            return f"({_amount(left, asked)}) {op} ({by})"
    raise ExpressionError(f"PromQL 里没有这一列：{node}")


def _number(value: float) -> str:
    return repr(int(value)) if value == int(value) else repr(value)
