"""PromExpr：指标库的数据集里，一个指标怎么算（c4-model/report/code-datasets.html）。

指标 = 一句 PromQL + 汇总方式。PromQL 说「每个容器此刻是多少」，汇总方式说「几个放到一起取哪个」：
按服务看时一个服务有几个副本，一格时间里有几十个采样，都按它合成一个数。

★ 内存这类要用「最大」：取平均会把冲到上限的那一下抹平，正好是要看的。
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from ..connections import Series
from .expr import ExprError

__all__ = ["TIME_FIELD", "PromExpr", "Rollup", "labels_of"]

#: 指标库的数据集只有一个时间字段，就是采样时间。两个下划线开头的标签名是 Prometheus 留给自己用的，
#: 不会和真的标签重名
TIME_FIELD = "__time__"

_LABEL = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")


class Rollup(StrEnum):
    """几条线、几个采样怎么合成一个数。"""

    MAX = "max"
    AVG = "avg"
    #: 几条线相加；一格时间里取相加以后最大的那个（不能把不同时刻的加起来）
    SUM = "sum"

    @property
    def over_time(self) -> str:
        return "avg" if self is Rollup.AVG else "max"


@dataclass(frozen=True)
class PromExpr:
    """和 MetricExpr 是同一组用法；不引用字段，所以 cols 总是空的。"""

    promql: str
    rollup: Rollup
    cols: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @classmethod
    def parse(cls, text: str | None, rollup: Rollup) -> PromExpr:
        """这里只管空不空；写得对不对由 Prometheus 说（保存前真的查一次）。"""
        if not text or not text.strip():
            raise ExprError("还没写 PromQL", 0)
        return cls(text.strip(), rollup)

    def text(self) -> str:
        return self.promql

    def display(self, labels: dict[str, str]) -> str:
        return self.promql


def labels_of(series: Iterable[Series]) -> list[str]:
    """结果里出现过的标签，按名字排。指标名（__name__）这类留给 Prometheus 自己的不算。"""
    found = {name for s in series for name in s.labels}
    return sorted(n for n in found if _LABEL.fullmatch(n) and not n.startswith("__"))
