from __future__ import annotations

import io
import re
from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_base import localize
from openpyxl import Workbook

from ..access import Caller
from ..i18n import t
from ..query import QueryFailure, QueryService
from .service import DashboardService

__all__ = ["DataExport"]

_BAD = re.compile(r"[\[\]:*?/\\]")


def _sheet_name(title: str, used: set[str]) -> str:
    base = _BAD.sub(" ", title).strip()[:28] or localize(t("chart.chart"))
    name, i = base, 2
    while name in used:
        name = f"{base[:26]}{i}"
        i += 1
    used.add(name)
    return name


class DataExport:
    def __init__(self, dashboards: DashboardService, query: QueryService) -> None:
        self._dashboards = dashboards
        self._query = query

    async def workbook(
        self,
        caller: Caller,
        dashboard_uuid: UUID,
        values: dict[str, Any],
        now: datetime,
    ) -> tuple[str, bytes]:
        d = await self._dashboards.get(caller, dashboard_uuid)
        wb = Workbook(write_only=True)
        used: set[str] = set()
        # 逐个：每张图是各自的一条统计 SQL，可能在不同的数据源上
        for bound, defn in await self._dashboards.bind_board(d, values, now):
            ws = wb.create_sheet(_sheet_name(localize(bound.title or t("chart.chart")), used))
            if defn is None:
                ws.append([localize(t("dataset.deleted"))])
                continue
            try:
                result = await self._query.run(caller, bound.query, bound.conditions)
            except QueryFailure as exc:
                ws.append([localize(exc.message)])
                continue
            ws.append([localize(c.label) for c in result.columns])
            for row in result.rows:
                ws.append(row)
            if result.truncated:
                ws.append([localize(t("export.truncated", count=result.limit))])
        if not d.charts:
            wb.create_sheet(localize(t("dashboard.dashboard"))).append(
                [localize(t("dashboard.noCharts"))]
            )
        buf = io.BytesIO()
        wb.save(buf)
        return f"{localize(d.shown)}.xlsx", buf.getvalue()
