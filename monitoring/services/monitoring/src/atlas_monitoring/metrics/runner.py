"""QueryRunner：两种数据源跑一次，结果是同一种样子。试运行、预览都用它。"""

from __future__ import annotations

import time

from .analytics import AnalyticsDb
from .model import QueryResult, ResultColumn, Row, Source
from .prometheus import PrometheusClient

__all__ = ["PROMQL_VALUE", "QueryRunner"]

#: PromQL 只有一个值，没有列名：先叫这个，人可以改
PROMQL_VALUE = "value"


class QueryRunner:
    def __init__(self, analytics: AnalyticsDb, prometheus: PrometheusClient) -> None:
        self.analytics = analytics
        self.prometheus = prometheus

    async def run(
        self, source: Source, query: str, *, value_column: str = PROMQL_VALUE
    ) -> QueryResult:
        if source is Source.SQL:
            return await self.analytics.run(query)
        started = time.perf_counter()
        samples = await self.prometheus.instant(query)
        elapsed = round((time.perf_counter() - started) * 1000)
        labels = sorted({name for s in samples for name in s.labels})
        rows: list[Row] = [
            {**{n: s.labels.get(n, "") for n in labels}, value_column: s.value} for s in samples
        ]
        columns = [*(ResultColumn(n, False) for n in labels), ResultColumn(value_column, True)]
        return QueryResult(columns, rows, elapsed)
