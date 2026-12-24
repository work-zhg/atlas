"""触发条件：解析成语法树，翻成中文、翻成 PromQL、用一行数算出会不会响。

三种用法出自同一棵树，所以页面上看到的、试运行算出来的、Prometheus 真正在算的是同一件事。
★ 不碰数据库、不发请求。
"""

from .evaluate import holds
from .promql import MetricRef, to_promql
from .syntax import ExpressionError, Node, parse
from .text import ValueName, to_text

__all__ = [
    "ExpressionError",
    "MetricRef",
    "Node",
    "ValueName",
    "holds",
    "parse",
    "to_promql",
    "to_text",
]
