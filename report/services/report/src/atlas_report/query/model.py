from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal, TypedDict
from uuid import UUID

from atlas_servicekit import Said
from pydantic import BaseModel, Field

from ..datasets import DataType

__all__ = [
    "Compare",
    "Condition",
    "DimRef",
    "FailureCode",
    "Grain",
    "QueryFailure",
    "QueryFailureOut",
    "QueryResult",
    "ResultColumn",
    "Scalar",
    "Sort",
    "StructuredQuery",
]

Grain = Literal["day", "week", "month", "quarter", "year"]
Scalar = str | int | float | bool | None


class DimRef(BaseModel):
    field: str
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
    by: str
    dir: Literal["asc", "desc"] = "asc"


class StructuredQuery(BaseModel):
    dataset: UUID
    dims: list[DimRef] = Field(default_factory=list)
    metrics: list[UUID] = Field(default_factory=list)
    filters: list[Condition] = Field(default_factory=list)
    sort: Sort | None = None
    limit: int = Field(default=1000, ge=1)
    top: int | None = Field(default=None, ge=1, le=50)


class Compare(StrEnum):
    YOY = "yoy"
    POP = "pop"


class ResultColumn(BaseModel):
    key: str
    kind: Literal["dim", "time", "metric"]
    label: Said
    field: str | None = None
    metric: UUID | None = None
    data_type: DataType | None = None
    unit: str = ""


class QueryResult(BaseModel):
    """data_until 是数据视图的数据截至时间，自己的库和监控指标没有；late 是它比该到的晚。

    unpriced 是图里有费用，而有的模型没有设置单价，费用按 0 计算。
    """

    columns: list[ResultColumn]
    rows: list[list[Scalar]]
    truncated: bool = False
    limit: int
    cached: bool = False
    fetched_at: str
    data_until: str | None = None
    late: bool = False
    unpriced: bool = False
    compare_rows: list[list[Scalar]] | None = None
    compare_note: Said | None = None


class FailureCode(StrEnum):
    NO_PERMISSION = "NO_PERMISSION"
    DATASET_DELETED = "DATASET_DELETED"
    FIELD_CHANGED = "FIELD_CHANGED"
    METRIC_DELETED = "METRIC_DELETED"
    METRIC_BROKEN = "METRIC_BROKEN"
    BAD_QUERY = "BAD_QUERY"
    CONNECTION_DELETED = "CONNECTION_DELETED"
    TIMEOUT = "TIMEOUT"
    BUSY = "BUSY"
    UNREACHABLE = "UNREACHABLE"
    FAILED = "FAILED"


class QueryFailureOut(TypedDict):
    code: FailureCode
    message: str
    details: dict[str, Any]


class QueryFailure(Exception):
    def __init__(self, code: FailureCode, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def view(self) -> QueryFailureOut:
        return {"code": self.code, "message": self.message, "details": self.details}
