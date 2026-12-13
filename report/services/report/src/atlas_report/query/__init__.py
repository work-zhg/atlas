"""取数领域：结构化查询 → SQL → 分析库。先问权限、再核对字段、再查缓存，最后才碰分析库。

不认识看板：看板上的图由看板领域先绑定筛选再交过来。依赖身份与权限、数据集、分析库。
"""

from .cache import ResultCache, jsonable
from .compare import shifted
from .compiler import Compiled, compile_query, metric_sql
from .model import (
    Compare,
    Condition,
    DimRef,
    FailureCode,
    QueryFailure,
    QueryResult,
    ResultColumn,
    Sort,
    StructuredQuery,
)
from .service import QueryService, TrialResult
from .validator import allowed_grains

__all__ = [
    "Compare",
    "Compiled",
    "Condition",
    "DimRef",
    "FailureCode",
    "QueryFailure",
    "QueryResult",
    "QueryService",
    "ResultCache",
    "ResultColumn",
    "Sort",
    "StructuredQuery",
    "TrialResult",
    "allowed_grains",
    "compile_query",
    "jsonable",
    "metric_sql",
    "shifted",
]
