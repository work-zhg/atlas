from __future__ import annotations

from ..connections import SqlWriter
from .expr import Agg, Bin, Col, Neg, Node, Num

__all__ = ["metric_sql"]


def metric_sql(node: Node | None, w: SqlWriter) -> str:
    if node is None:
        return "*"
    if isinstance(node, Num):
        return str(int(node.v)) if node.v.is_integer() else repr(node.v)
    if isinstance(node, Col):
        return w.quote(node.code)
    if isinstance(node, Neg):
        return f"(-{metric_sql(node.e, w)})"
    if isinstance(node, Bin):
        left, right = metric_sql(node.l, w), metric_sql(node.r, w)
        if node.op == "/":
            return f"({w.to_float(left)} / NULLIF({right}, 0))"
        return f"({left} {node.op} {right})"
    if isinstance(node, Agg):
        if node.fn == "COUNTD":
            return f"COUNT(DISTINCT {metric_sql(node.arg, w)})"
        return f"{node.fn}({metric_sql(node.arg, w)})"
    raise TypeError(f"不认识的语法树节点 {node!r}")
