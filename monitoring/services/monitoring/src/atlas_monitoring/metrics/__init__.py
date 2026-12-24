"""指标：把「查什么数」跑出来。

SQL 查分析库，到点跑一次，结果放在指标端口上等 Prometheus 来取；PromQL 由 Prometheus 自己算，
这里只在试运行时替人查一下。
"""

from .analytics import AnalyticsDb, StarRocksDb, check_sql
from .board import SnapshotBoard
from .collect import CollectJob, MetricStore
from .model import (
    Cell,
    Metric,
    MetricSpec,
    QueryResult,
    ResultColumn,
    Row,
    Snapshot,
    Source,
    label_of,
    metric_name,
    object_key,
)
from .prometheus import PrometheusClient, RuleGroup, Sample
from .runner import QueryRunner

__all__ = [
    "AnalyticsDb",
    "Cell",
    "CollectJob",
    "Metric",
    "MetricSpec",
    "MetricStore",
    "PrometheusClient",
    "QueryResult",
    "QueryRunner",
    "ResultColumn",
    "Row",
    "RuleGroup",
    "Sample",
    "Snapshot",
    "SnapshotBoard",
    "Source",
    "StarRocksDb",
    "check_sql",
    "label_of",
    "metric_name",
    "object_key",
]
