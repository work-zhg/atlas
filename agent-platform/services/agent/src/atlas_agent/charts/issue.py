"""图表 · 一个问题（c4-model/agent/chart/code-chart-render.html · ChartIssue）。

目录、取数、字段核对都产出它，出图按类别决定停在哪一步、怎么写回执。单独成一个模块是为了让
目录、取数（出图的下层）也能用它而不反向依赖出图。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

__all__ = ["ChartIssue", "IssueCategory"]


class IssueCategory(StrEnum):
    """按检查的顺序排：出图遇到第一类就停，这一类的问题一次说全。"""

    TYPE = "type"  # 图表类型不在第一期的 10 种里
    OPTION = "option"  # 不认识、被禁止、旧写法、取值不对
    DATA = "data"  # 数据没给、给了两种、文件不存在、格式不对
    LIMIT = "limit"  # 行数、体积超上限
    FIELD = "field"  # 这种图必填的字段没给
    COLUMN = "column"  # 映射的列不在数据里、类型说不通


@dataclass(frozen=True)
class ChartIssue:
    category: IssueCategory
    #: 出在哪一项：yField、options.axis.y.title、data_file……
    path: str
    #: 哪里不对
    message: str
    #: 怎么改；没有就空
    hint: str = ""

    def text(self) -> str:
        return f"{self.message}；{self.hint}" if self.hint else self.message
