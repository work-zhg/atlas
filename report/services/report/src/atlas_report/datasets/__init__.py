"""数据集领域：一张表 + 字段含义 + 指标表达式 + 谁能看，以及表结构变了怎么办；
报表平台里唯一管口径的地方。

依赖身份与权限（登记私有数据集）和分析库（读表结构）；不认识看板和图表。
"""

from .expr import AGG_FNS, Agg, Bin, Col, ExprError, MetricExpr, Neg, Node, Num, suggest_type
from .job import SchemaCheckJob
from .model import (
    ColumnSnapshot,
    Dataset,
    DatasetDef,
    DatasetField,
    DatasetSource,
    DataType,
    FieldDef,
    FieldKind,
    Metric,
    MetricDef,
    TimeGrain,
    kind_of,
)
from .promql import TIME_FIELD, PromExpr, Rollup, labels_of
from .repository import DatasetFilter, DatasetRepository, DatasetUsage
from .schema import SchemaDiff
from .service import (
    DatasetCreate,
    DatasetPatch,
    DatasetService,
    FieldPatch,
    MetricDraft,
    PromqlCreate,
)

__all__ = [
    "AGG_FNS",
    "TIME_FIELD",
    "Agg",
    "Bin",
    "Col",
    "ColumnSnapshot",
    "DataType",
    "Dataset",
    "DatasetCreate",
    "DatasetDef",
    "DatasetField",
    "DatasetFilter",
    "DatasetPatch",
    "DatasetRepository",
    "DatasetService",
    "DatasetSource",
    "DatasetUsage",
    "ExprError",
    "FieldDef",
    "FieldKind",
    "FieldPatch",
    "Metric",
    "MetricDef",
    "MetricDraft",
    "MetricExpr",
    "Neg",
    "Node",
    "Num",
    "PromExpr",
    "PromqlCreate",
    "Rollup",
    "SchemaCheckJob",
    "SchemaDiff",
    "TimeGrain",
    "kind_of",
    "labels_of",
    "suggest_type",
]
