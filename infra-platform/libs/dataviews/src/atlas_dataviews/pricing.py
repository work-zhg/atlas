from __future__ import annotations

import logging
from collections.abc import Collection, Iterable
from uuid import UUID

from atlas_ucclient import BatchCache

from .errors import ViewError
from .model import Asker, DataView, Limits
from .permit import ViewPermit
from .queries import ViewQueries
from .text import quoted

__all__ = ["COST", "ModelPrices"]

logger = logging.getLogger(__name__)

COST = "cost"
_MODEL, _CALLS = "model", "call_count"
KEEP_S = 60.0
LIMITS = Limits(seconds=10, rows=200)


class ModelPrices:
    def __init__(self, queries: ViewQueries, *, keep_s: float = KEEP_S) -> None:
        self._queries = queries
        self._keep_s = keep_s
        self._missing: BatchCache[tuple[UUID, str], list[str]] = BatchCache()

    async def missing(
        self, views: Iterable[DataView], used: Collection[str], asker: Asker, permit: ViewPermit
    ) -> list[str]:
        view = next((v for v in views if _priced(v)), None)
        if view is None or COST not in used:
            return []

        async def load() -> list[str]:
            return await self._ask(view, asker, permit)

        try:
            return await self._missing.get((asker.tenant_uuid, view.name), self._keep_s, load)
        except ViewError as exc:
            logger.warning("没查成哪些模型没有单价：%s", exc.message)
            return []

    async def _ask(self, view: DataView, asker: Asker, permit: ViewPermit) -> list[str]:
        sql = (
            f"SELECT {_MODEL} FROM {quoted(view.name)} "
            f"WHERE {quoted(view.date_column)} >= DATE_SUB(CURDATE(), INTERVAL 30 DAY) "
            f"GROUP BY {_MODEL} HAVING SUM({_CALLS}) > 0 AND SUM({COST}) = 0"
        )
        found = await self._queries.run(sql, asker, permit, LIMITS)
        return [str(model) for (model,) in found.rows if model]


def _priced(view: DataView) -> bool:
    return all(view.column(name) for name in (COST, _MODEL, _CALLS))
