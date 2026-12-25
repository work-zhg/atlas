"""StructuredQuery、Condition、QueryResult、QueryFailure（c4-model/report/code-query.html）。

结构化查询说的是「要什么数」，不是 SQL：数据集、维度（时间带粒度）、指标、图表自己的筛选、排序、
条数。
图表把它存成定义（rp_chart.query）；编辑器预览、第二期智能体直接交它。平台每次按它生成 SQL。
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal, TypedDict
from uuid import UUID

from pydantic import BaseModel, Field

from ..datasets import DataType

__all__ = [
    "Compare",
    "Condition",
    "DimRef",
    "FailureCode",
    "QueryFailure",
    "QueryFailureOut",
    "QueryResult",
    "ResultColumn",
    "Scalar",
    "Sort",
    "StructuredQuery",
]

Grain = Literal["day", "week", "month", "quarter", "year"]
#: 结果里的一格、条件里的一个值
Scalar = str | int | float | bool | None


class DimRef(BaseModel):
    field: str
    #: 时间字段按什么粒度分组（不给按数据集的粒度）。指标库的不能给：一格多宽按时间范围自动定
    grain: Grain | None = None


class Condition(BaseModel):
    """一个筛选条件。值永远作为参数传给库。

    in / not_in   字段属于 / 不属于这些值
    range         时间在 [values[0], values[1]) 里（ISO 日期；指标库的到秒，带时区。空 = 不限）
    """

    field: str
    op: Literal["in", "not_in", "range"] = "in"
    values: list[Scalar] = Field(default_factory=list)
    source: Literal["chart", "board"] = "chart"


class Sort(BaseModel):
    #: d0、d1…（第几个维度）或 m0、m1…（第几个指标）
    by: str
    dir: Literal["asc", "desc"] = "asc"


class StructuredQuery(BaseModel):
    dataset: UUID
    dims: list[DimRef] = Field(default_factory=list)
    metrics: list[UUID] = Field(default_factory=list)
    filters: list[Condition] = Field(default_factory=list)
    sort: Sort | None = None
    #: 最多几行；指标库按时间画的不看它，几条线由 top 说
    limit: int = Field(default=1000, ge=1)
    #: 只留第一个指标最高的几条线；只有指标库的数据集支持
    top: int | None = Field(default=None, ge=1, le=50)


class Compare(StrEnum):
    #: 去年同期：时间范围往前挪 12 个月
    YOY = "yoy"
    #: 上一段时间：往前挪一个同样长的区间
    POP = "pop"


class ResultColumn(BaseModel):
    key: str
    kind: Literal["dim", "time", "metric"]
    label: str
    field: str | None = None
    metric: UUID | None = None
    data_type: DataType | None = None


class QueryResult(BaseModel):
    columns: list[ResultColumn]
    rows: list[list[Scalar]]
    #: 超过行数上限：只给了前面的
    truncated: bool = False
    limit: int
    cached: bool = False
    fetched_at: str
    #: 指标卡的对比期（同样的列）；对比期没数据时 rows 为空，note 写原因
    compare_rows: list[list[Scalar]] | None = None
    compare_note: str | None = None


class FailureCode(StrEnum):
    NO_PERMISSION = "NO_PERMISSION"
    DATASET_DELETED = "DATASET_DELETED"
    FIELD_CHANGED = "FIELD_CHANGED"
    METRIC_DELETED = "METRIC_DELETED"
    METRIC_BROKEN = "METRIC_BROKEN"
    BAD_QUERY = "BAD_QUERY"
    CONNECTION_DELETED = "CONNECTION_DELETED"
    CONNECTION_REVOKED = "CONNECTION_REVOKED"
    TIMEOUT = "TIMEOUT"
    BUSY = "BUSY"
    UNREACHABLE = "UNREACHABLE"
    FAILED = "FAILED"


class QueryFailureOut(TypedDict):
    code: FailureCode
    message: str
    details: dict[str, Any]


class QueryFailure(Exception):
    """取不到数：不是报错，取数接口回 200 和这个原因，图上说一句话。"""

    def __init__(self, code: FailureCode, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def view(self) -> QueryFailureOut:
        return {"code": self.code, "message": self.message, "details": self.details}
