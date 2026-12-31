from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Collection, Mapping
from datetime import datetime

from atlas_base import uuid7

from .catalog import ViewCatalog
from .errors import CheckFailed, ViewDenied, ViewError
from .gate import Gate
from .i18n import t
from .journal import CHECKS_FAILED, Entry, LoggedQueries, QueryLog
from .meaning import Meanings
from .model import Asker, Checked, DataView, Limits, Meaning, ResultColumn, ViewResult
from .permit import ViewPermit
from .reader import SqlReader
from .rewrite import TenantFilter
from .verify import RewriteCheck
from .warehouse import Rows, ViewReader

__all__ = ["ViewQueries"]

logger = logging.getLogger(__name__)

Alarm = Callable[[str], Awaitable[None]]


class ViewQueries:
    def __init__(
        self,
        reader: ViewReader,
        catalog: ViewCatalog,
        gate: Gate,
        *,
        log: QueryLog | None = None,
        alarm: Alarm | None = None,
        tenant_filter: type[TenantFilter] = TenantFilter,
    ) -> None:
        self._reader = reader
        self._catalog = catalog
        self._gate = gate
        self._log = log or LoggedQueries()
        self._alarm = alarm
        self._sql = SqlReader()
        self._filter = tenant_filter
        self._check = RewriteCheck()

    async def views(self, asker: Asker) -> list[DataView]:
        return [v for v in (await self._catalog.views()).values() if asker.sees(v)]

    async def until(self, names: Collection[str]) -> datetime:
        return await self._catalog.until(names)

    async def check(self, sql: str, asker: Asker, permit: ViewPermit) -> Checked:
        known = {v.name.lower(): v for v in await self.views(asker)}
        tree = self._sql.read(sql, known)
        meanings = Meanings(tree)
        columns = meanings.columns()
        if missing := await permit.missing(tree.views, asker):
            raise ViewDenied(missing)
        until = await self._catalog.until([v.name for v in tree.views])
        sent = self._filter.apply(tree, asker, until)
        try:
            self._check.verify(sent, asker, [s.view for s in tree.sources])
        except CheckFailed:
            await self._report(asker, tree.views)
            raise
        return Checked(sent, tree.views, columns, frozenset(meanings.used - {""}), until)

    async def run(self, sql: str, asker: Asker, permit: ViewPermit, limits: Limits) -> ViewResult:
        checked = await self.check(sql, asker, permit)
        query_uuid = uuid7()
        async with self._gate.hold(asker.tenant_uuid):
            started = time.monotonic()
            outcome, count = "failed", 0
            try:
                found = await self._reader.rows(
                    checked.sent, Limits(limits.seconds, limits.rows + 1)
                )
                outcome, count = "ok", len(found.rows)
            except ViewError as exc:
                outcome = str(exc.details.get("why") or "refused")
                raise
            finally:
                ms = round((time.monotonic() - started) * 1000)
                names = [v.name for v in checked.views]
                self._log.write(Entry(query_uuid, asker, names, ms, outcome, count))
        return ViewResult(
            query_uuid=query_uuid,
            checked=checked,
            columns=_columns(found, checked.columns),
            rows=found.rows[: limits.rows],
            more=len(found.rows) > limits.rows,
            ms=ms,
        )

    async def _report(self, asker: Asker, views: Collection[DataView]) -> None:
        CHECKS_FAILED.inc()
        names = ", ".join(v.name for v in views)
        logger.error(
            "加完企业条件以后复核没通过，没有执行：%s（企业 %s）", names, asker.tenant_uuid
        )
        if self._alarm is not None:
            await self._alarm(t("view.alarm", views=names))


def _columns(found: Rows, known: Mapping[str, Meaning]) -> list[ResultColumn]:
    out = []
    for name, kind in found.columns:
        meaning = known.get(name.lower()) or Meaning()
        out.append(ResultColumn(name, kind, meaning.title, meaning.unit))
    return out
