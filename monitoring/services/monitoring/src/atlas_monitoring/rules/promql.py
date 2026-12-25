from __future__ import annotations

from collections.abc import Callable, Sequence

from .syntax import Arith, Column, Compare, Logic, Node, Number, columns_of

__all__ = ["MetricRef", "to_promql"]

type MetricRef = Callable[[str], str]


def to_promql(node: Node, *, labels: Sequence[str], metric: MetricRef) -> str:
    match node:
        case Number(value):
            return repr(int(value)) if value == int(value) else repr(value)
        case Column(name):
            return f"max by ({', '.join(labels)}) ({metric(name)})"
        case Compare(op, left, right) | Arith(op, left, right) | Logic(op, left, right):
            a = to_promql(left, labels=labels, metric=metric)
            b = to_promql(right, labels=labels, metric=metric)
            if isinstance(node, Arith) and op == "/" and any(columns_of(right)):
                b = f"({b}) != 0"
            both = any(columns_of(left)) and any(columns_of(right))
            join = f"{op} on ({', '.join(labels)})" if both else op
            return f"({a}) {join} ({b})"
