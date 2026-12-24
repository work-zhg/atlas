"""条件翻成 PromQL。

★ 每个值先 `max by (维度)`：服务换副本的那一会儿，同一个数会有新旧两份，不先并成一份，两个值
  相除时 Prometheus 会报「多对多」，整条规则都不算。
★ 两个值放在一起时写明 `on (维度)`：只有同一家企业、同一个模型的费用和次数才能相除、相比。
★ 除数写成 `(b != 0)`：等于 0 的那一行直接没了，不会得到无穷大而误响。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from .syntax import Arith, Column, Compare, Logic, Node, Number, columns_of

__all__ = ["MetricRef", "to_promql"]

#: 列名 → 取这个值的 PromQL（一个指标加选择条件，或者用户自己写的那句）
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
