from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from prometheus_client import Counter, Histogram

from .model import Asker

__all__ = ["CHECKS_FAILED", "Entry", "LoggedQueries", "QueryLog"]

logger = logging.getLogger(__name__)

QUERIES = Counter("data_view_queries_total", "查数据视图的次数", ["outcome"])
SECONDS = Histogram(
    "data_view_query_seconds",
    "查一次数据视图用了多久",
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30),
)
CHECKS_FAILED = Counter(
    "data_view_checks_failed_total", "加完企业条件以后复核没通过的次数；大于 0 说明查询组件有错"
)


@dataclass(frozen=True)
class Entry:
    query_uuid: UUID
    asker: Asker
    views: Sequence[str]
    ms: int
    outcome: str
    rows: int = 0


class QueryLog(Protocol):
    def write(self, entry: Entry) -> None: ...


class LoggedQueries:
    def write(self, entry: Entry) -> None:
        QUERIES.labels(entry.outcome).inc()
        SECONDS.observe(entry.ms / 1000)
        logger.info(
            "查了数据视图",
            extra={
                "query_uuid": str(entry.query_uuid),
                "tenant": str(entry.asker.tenant_uuid),
                "uid": entry.asker.uid or "",
                "views": ",".join(entry.views),
                "ms": entry.ms,
                "outcome": entry.outcome,
                "rows": entry.rows,
            },
        )
