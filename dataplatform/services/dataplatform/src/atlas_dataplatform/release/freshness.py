"""FreshnessBoard：企业看得到的「数据更新情况」。主题的几张表全部换完，才更新到那一天。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from ..catalog import TableInfo
from ..db.session import Sessions
from ..warehouse import Warehouse
from .repository import ReleaseRepository

__all__ = ["FreshnessBoard", "Released"]

FRESHNESS_TABLE = "data_freshness"


@dataclass(frozen=True)
class Released:
    """一个主题更新到哪天。"""

    biz_date: date | None
    released_at: datetime | None


class FreshnessBoard:
    def __init__(self, sessions: Sessions, warehouse: Warehouse) -> None:
        self._sessions = sessions
        self._warehouse = warehouse
        #: 已经写进分析库的：没变化就不再写
        self._shown: dict[str, tuple[date, datetime]] = {}

    async def refresh(self, topic_tables: Sequence[TableInfo]) -> date | None:
        """主题的几张表都换完了，才更新各企业看得到的「数据更新情况」。返回更新到哪天。

        调度每几秒调一次：执行器换完表就挂了也不会漏。没变化就不写。
        """
        ids = [t.table_uuid for t in topic_tables]
        async with self._sessions() as s:
            repo = ReleaseRepository(s)
            latest = await repo.latest_complete(ids)
            releases = await repo.on(ids, latest) if latest else {}
        if latest is None:
            return None
        now = {
            t.code: (latest, releases[t.table_uuid].released_at)
            for t in topic_tables
            if t.published
        }
        if all(self._shown.get(code) == value for code, value in now.items()):
            return latest
        await self._warehouse.upsert(
            FRESHNESS_TABLE,
            ("table_name", "table_title", "biz_date", "released_at"),
            [
                (
                    t.code,
                    t.title,
                    latest.isoformat(),
                    f"{releases[t.table_uuid].released_at:%Y-%m-%d %H:%M:%S}",
                )
                for t in topic_tables
                if t.published
            ],
        )
        self._shown |= now
        return latest

    async def latest(self, topic_tables: Sequence[TableInfo]) -> Released:
        ids = [t.table_uuid for t in topic_tables]
        async with self._sessions() as s:
            repo = ReleaseRepository(s)
            latest = await repo.latest_complete(ids)
            if latest is None:
                return Released(None, None)
            releases = await repo.on(ids, latest)
        return Released(latest, max(r.released_at for r in releases.values()))
