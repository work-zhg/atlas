"""DataExport：导出看板的数据，每张图一个工作表（c4-model/report/code-dashboards.html）。

按导出人当前的筛选和权限逐张图取数（和看板上看到的一样）；没权限、字段已变的图那一页写一句说明；
行数上限和取数一样。PDF、图片在浏览器里导出（浏览器里已经按导出人的权限画好了图）。
"""

from __future__ import annotations

import io
import re
from datetime import datetime
from typing import Any
from uuid import UUID

from openpyxl import Workbook

from ..access import Caller
from ..query import QueryFailure, QueryService
from .service import DashboardService

__all__ = ["DataExport"]

_BAD = re.compile(r"[\[\]:*?/\\]")


def _sheet_name(title: str, used: set[str]) -> str:
    base = _BAD.sub(" ", title).strip()[:28] or "图表"
    name, i = base, 2
    while name in used:
        name = f"{base[:26]}{i}"
        i += 1
    used.add(name)
    return name


class DataExport:
    """按导出人当前的筛选和权限逐张图取数，一张图一个工作表。"""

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
        """→ (文件名, xlsx 内容)。"""
        d = await self._dashboards.get(caller, dashboard_uuid)
        wb = Workbook(write_only=True)
        used: set[str] = set()
        # 逐个：每张图是各自的一条统计 SQL，可能在不同的数据源上
        for bound, defn in await self._dashboards.bind_board(d, values, now):
            ws = wb.create_sheet(_sheet_name(bound.title or "图表", used))
            if defn is None:
                ws.append(["用到的数据集已被删除"])
                continue
            try:
                result = await self._query.run(caller, bound.query, bound.conditions)
            except QueryFailure as exc:
                ws.append([exc.message])
                continue
            ws.append([c.label for c in result.columns])
            for row in result.rows:
                ws.append(row)
            if result.truncated:
                ws.append([f"只导出了前 {result.limit} 行"])
        if not d.charts:
            wb.create_sheet("看板").append(["这个看板还没有图表"])
        buf = io.BytesIO()
        wb.save(buf)
        return f"{d.name}.xlsx", buf.getvalue()
