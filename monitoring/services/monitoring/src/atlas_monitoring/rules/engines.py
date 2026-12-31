from __future__ import annotations

from atlas_dataviews import (
    Asker,
    ColumnType,
    Limits,
    ViewPermit,
    ViewQueries,
    cell_of,
    number_of,
)

from ..metrics import PrometheusClient
from ..settings import MonitoringSettings
from .definition import Column, RuleDef
from .promql import VALUE, alert_expression
from .syntax import ColumnKind, parse
from .table import Row, Table
from .text import wording

__all__ = ["RuleQueries", "alerting_expression"]


def alerting_expression(d: RuleDef, index: int) -> str:
    return alert_expression(parse(d.conditions[index].when, d.kinds), d.query)


class RuleQueries:
    def __init__(
        self,
        views: ViewQueries,
        prometheus: PrometheusClient,
        settings: MonitoringSettings,
    ) -> None:
        self._views = views
        self._prometheus = prometheus
        self._settings = settings

    async def sql(self, query: str, asker: Asker, permit: ViewPermit) -> Table:
        s = self._settings
        found = await self._views.run(
            query, asker, permit, Limits(s.biz_query_timeout_s, s.biz_max_objects)
        )
        columns = [
            Column(
                name=c.name,
                kind=_kind(c.type),
                titles=wording(c.title),
                units=wording(c.unit),
            )
            for c in found.columns
        ]
        checked = found.checked
        return Table(
            columns=columns,
            rows=[
                {c.name: cell_of(v, c.type) for c, v in zip(found.columns, cells, strict=True)}
                for cells in found.rows
            ],
            more=found.more,
            ms=found.ms,
            until=checked.until,
            sent=checked.sent,
            views=checked.views,
            used=checked.used,
        )

    async def promql(self, query: str) -> Table:
        samples, ms = await self._prometheus.sampled(query)
        labels = sorted({name for s in samples for name in s.labels})
        columns = [Column(name=n, kind=ColumnKind.TEXT) for n in labels]
        columns.append(Column(name=VALUE, kind=ColumnKind.NUMBER))
        most = self._settings.biz_max_objects
        rows: list[Row] = [
            {**{n: s.labels.get(n) for n in labels}, VALUE: number_of(s.value)}
            for s in samples[:most]
        ]
        return Table(columns=columns, rows=rows, more=len(samples) > most, ms=ms)


def _kind(given: ColumnType) -> ColumnKind:
    return ColumnKind.NUMBER if given is ColumnType.NUMBER else ColumnKind.TEXT
