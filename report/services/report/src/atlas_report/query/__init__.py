"""取数领域：结构化查询 → SQL 或 PromQL → 分析库。先问权限、再核对字段、再查缓存，最后才碰分析库。

不认识看板：看板上的图由看板领域先绑定筛选再交过来。依赖身份与权限、数据集、分析库。
"""

from .cache import ResultCache, jsonable
from .compare import ComparePeriod
from .compiler import Compiled, SqlCompiler
from .model import (
    Compare,
    Condition,
    DimRef,
    FailureCode,
    QueryFailure,
    QueryFailureOut,
    QueryResult,
    ResultColumn,
    Scalar,
    Sort,
    StructuredQuery,
)
from .service import QueryService, TrialError, TrialValue
from .validator import QueryValidator

__all__ = [
    "Compare",
    "ComparePeriod",
    "Compiled",
    "Condition",
    "DimRef",
    "FailureCode",
    "QueryFailure",
    "QueryFailureOut",
    "QueryResult",
    "QueryService",
    "QueryValidator",
    "ResultCache",
    "ResultColumn",
    "Scalar",
    "Sort",
    "SqlCompiler",
    "StructuredQuery",
    "TrialError",
    "TrialValue",
    "jsonable",
]
