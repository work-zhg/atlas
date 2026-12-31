from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal
from uuid import UUID

from atlas_base import utcnow
from atlas_dataviews import COST, Asker, GrantedPermit, ModelPrices, ViewError

from ..access import AccessControl, Caller, NoDataPermission
from ..connections import (
    Busy,
    ConnStatus,
    DbError,
    DbErrorKind,
    PromSession,
    Series,
)
from ..datasets import (
    DatasetDef,
    DatasetService,
    DataType,
    FieldKind,
    Language,
    Origin,
    TimeGrain,
)
from ..errors import NotFound
from ..i18n import t
from ..params import Params
from ..sources import Column, Found, Place, SourceReader
from .cache import ResultCache, jsonable
from .clock import Moments
from .compare import ComparePeriod
from .compiler import Compiled, SqlCompiler
from .failures import DOWN, of_source, of_views
from .model import (
    Compare,
    Condition,
    DimRef,
    FailureCode,
    QueryFailure,
    QueryResult,
    ResultColumn,
    Scalar,
    StructuredQuery,
)
from .promql import PromCompiler, PromPlan
from .validator import QueryValidator

__all__ = ["DatasetRows", "QueryService"]

logger = logging.getLogger(__name__)

ROWS_SHOWN: Final = 100
PROMQL_TTL_S: Final = 15
MINUTES_TTL_S: Final = 60


@dataclass(frozen=True)
class _Page:
    rows: list[list[Scalar]]
    truncated: bool
    until: datetime | None = None
    unpriced: bool = False


@dataclass(frozen=True)
class _Plan:
    columns: list[ResultColumn]
    cache_key: dict[str, Any]
    ttl_s: int
    fetch: Callable[[], Awaitable[_Page]]


@dataclass(frozen=True)
class CurrentValue:
    object: str
    metric: str
    value: float | None
    unit: str
    data_type: DataType


@dataclass(frozen=True)
class DatasetRows:
    columns: Sequence[Column] = ()
    rows: Sequence[tuple[Any, ...]] = ()
    current: Sequence[CurrentValue] = ()
    more: bool = False


class QueryService:
    def __init__(
        self,
        access: AccessControl,
        datasets: DatasetService,
        reader: SourceReader,
        cache: ResultCache,
        *,
        prices: ModelPrices,
        moments: Moments,
        params: Callable[[], Awaitable[Params]],
    ) -> None:
        self.access = access
        self.datasets = datasets
        self.reader = reader
        self.cache = cache
        self.moments = moments
        self._prices = prices
        self._params = params
        self._permit = GrantedPermit()

    async def run(
        self,
        caller: Caller,
        q: StructuredQuery,
        conditions: list[Condition] | None = None,
        *,
        compare: Compare | None = None,
        refresh: bool = False,
    ) -> QueryResult:
        conditions = conditions or []
        system = await self._params()
        defn = await self.definition(caller, q.dataset)
        QueryValidator.check(q, conditions, defn, row_limit=system.row_limit)
        if defn.lang is Language.PROMQL and any(d.field == defn.time_field for d in q.dims):
            q = q.model_copy(update={"limit": system.row_limit})
        main = await self._fetch(caller, defn, q, conditions, system, refresh=refresh)
        if compare is not None:
            prev_conds, note = ComparePeriod(compare).shifted(conditions, defn)
            if prev_conds is None:
                main.compare_note = note
            else:
                prev = await self._fetch(caller, defn, q, prev_conds, system, refresh=refresh)
                main.compare_rows = prev.rows
                if not prev.rows or all(v is None for r in prev.rows for v in r[len(q.dims) :]):
                    main.compare_note = t("compare.noData")
        return main

    def spark(self, q: StructuredQuery, defn: DatasetDef) -> StructuredQuery | None:
        if not defn.time_field or not q.metrics:
            return None
        grain: Literal["day", "month"] | None = None
        if defn.time_grain is not TimeGrain.MINUTE:
            grain = "day" if defn.time_grain is TimeGrain.DAY else "month"
        return q.model_copy(
            update={
                "dims": [DimRef(field=defn.time_field, grain=grain)],
                "metrics": q.metrics[:1],
                "sort": None,
                "limit": 400,
            }
        )

    async def definition(self, caller: Caller, dataset_uuid: UUID) -> DatasetDef:
        defn = await self.datasets.definition(dataset_uuid)
        if defn is None:
            raise QueryFailure(FailureCode.DATASET_DELETED, t("dataset.deleted"))
        try:
            await self.access.can_read(caller, defn.ref())
        except NoDataPermission as exc:
            raise QueryFailure(FailureCode.NO_PERMISSION, exc.message, **exc.details) from exc
        return defn

    async def rows(self, caller: Caller, dataset_uuid: UUID) -> DatasetRows:
        defn = await self.definition(caller, dataset_uuid)
        place = await self._place(defn)
        if place.language is Language.PROMQL:
            return await self._metric_rows(caller, place, defn)
        writer = self.reader.writer(place)

        async def read() -> Found:
            inner = self.reader.inner(place, defn.sql)
            sql = f"SELECT * FROM (\n{inner}\n) AS d"
            if defn.time_field:
                sql += f" ORDER BY {writer.quote(defn.time_field)} DESC"
            sql += f" LIMIT {ROWS_SHOWN + 1}"
            who = await self._asker(caller, defn)
            return await self.reader.rows(place, sql, [], who, self._permit, limit=ROWS_SHOWN)

        found = await self._guarded(place, read)
        columns = [
            Column(c.name, c.db_type, defn.label(c.name), c.unit or "") for c in found.columns
        ]
        return DatasetRows(columns, found.rows, more=found.more)

    async def _metric_rows(self, caller: Caller, place: Place, defn: DatasetDef) -> DatasetRows:
        labels = [c for c, f in defn.fields.items() if f.kind is FieldKind.DIMENSION]
        metrics = [m for m in defn.metrics.values() if m.expr is not None]
        q = StructuredQuery(
            dataset=defn.dataset_uuid,
            dims=[DimRef(field=c) for c in labels],
            metrics=[m.metric_uuid for m in metrics],
            limit=ROWS_SHOWN,
        )
        plan = PromCompiler.compile(defn, q, [], self.moments.real)
        page = await self._guarded(place, lambda: self._series(caller, place, plan, q))
        out = [
            CurrentValue(_told(row[: len(labels)]), m.name, float(value), m.unit, m.data_type)
            for i, m in enumerate(metrics, len(labels))
            for row in page.rows
            if isinstance(value := row[i], int | float)
        ]
        more = page.truncated or len(out) > ROWS_SHOWN
        return DatasetRows(current=out[:ROWS_SHOWN], more=more)

    async def _place(self, defn: DatasetDef) -> Place:
        try:
            return await self.reader.place(defn.origin, defn.conn_uuid)
        except NotFound as exc:
            raise QueryFailure(FailureCode.CONNECTION_DELETED, t("source.deleted")) from exc

    async def _asker(self, caller: Caller, defn: DatasetDef) -> Asker:
        if defn.origin is not Origin.VIEW:
            return caller.asker
        platform = await self.access.at_platform(caller)
        return Asker(caller.tenant_uuid, caller.auth_uid, platform)

    async def _fetch(
        self,
        caller: Caller,
        defn: DatasetDef,
        q: StructuredQuery,
        conditions: list[Condition],
        system: Params,
        *,
        refresh: bool,
    ) -> QueryResult:
        place = await self._place(defn)
        plan = await self._plan(caller, place, defn, q, conditions, system)

        async def run() -> QueryResult:
            return await self._execute(place, defn, plan, q.limit)

        await self.reader.connections.release_session()
        result, cached = await self.cache.get_or_run(
            caller.tenant_uuid,
            defn.dataset_uuid,
            defn.version,
            {"q": q.model_dump(mode="json"), **plan.cache_key},
            run,
            ttl_s=plan.ttl_s,
            wait_s=float(system.default_timeout_s + 5),
            refresh=refresh,
            dump=lambda r: r.model_dump(mode="json"),
            load=QueryResult.model_validate,
        )
        if cached:
            result = result.model_copy(update={"cached": True, "columns": plan.columns})
        if defn.views and await self.moments.late(defn.views):
            result = result.model_copy(update={"late": True})
        return result

    async def _plan(
        self,
        caller: Caller,
        place: Place,
        defn: DatasetDef,
        q: StructuredQuery,
        conditions: list[Condition],
        system: Params,
    ) -> _Plan:
        if place.language is Language.PROMQL:
            prom = PromCompiler.compile(defn, q, conditions, self.moments.real)
            ttl = min(PROMQL_TTL_S, system.cache_ttl_s)
            return _Plan(
                prom.columns, prom.cache_key, ttl, lambda: self._series(caller, place, prom, q)
            )
        writer = self.reader.writer(place)
        compiled = SqlCompiler.compile(
            defn, q, conditions, writer, self.reader.inner(place, defn.sql), limit=q.limit
        )
        key = {"c": [c.model_dump(mode="json") for c in conditions], "limit": q.limit}
        ttl = system.cache_ttl_s
        who = await self._asker(caller, defn)
        if await self.moments.by_minutes(defn.views):
            ttl = min(MINUTES_TTL_S, ttl)
        return _Plan(compiled.columns, key, ttl, lambda: self._table(who, place, compiled, q.limit))

    async def _table(self, who: Asker, place: Place, compiled: Compiled, limit: int) -> _Page:
        found = await self.reader.rows(
            place, compiled.sql, compiled.params, who, self._permit, limit=limit
        )
        costs = {COST} & {c.field for c in found.columns[: compiled.width]}
        unpriced = await self._prices.missing(found.views, costs, who, self._permit)
        rows = [[jsonable(v) for v in r[: compiled.width]] for r in found.rows]
        return _Page(rows, found.more, found.until, bool(unpriced))

    async def _series(
        self, caller: Caller, place: Place, plan: PromPlan, q: StructuredQuery
    ) -> _Page:
        async def ask(session: PromSession, timeout_s: int) -> list[Series]:
            grid = plan.grid
            if grid is None:
                return await session.instant(plan.promql, at=plan.at, timeout_s=timeout_s)
            return await session.range(
                plan.promql,
                start=grid.start + grid.step,
                end=grid.end,
                step=grid.step,
                timeout_s=timeout_s,
            )

        rows, truncated = plan.rows(await self.reader.ask(place, caller.asker, ask), q)
        return _Page(rows, truncated)

    async def _execute(
        self, place: Place, defn: DatasetDef, plan: _Plan, limit: int
    ) -> QueryResult:
        started = time.monotonic()
        page = await self._guarded(place, plan.fetch)
        logger.debug("取数 %s 行，%.0f ms", len(page.rows), (time.monotonic() - started) * 1000)
        until = self.moments.aware(page.until) if page.until is not None else None
        return QueryResult(
            columns=plan.columns,
            rows=page.rows,
            truncated=page.truncated,
            limit=limit,
            cached=False,
            fetched_at=utcnow().isoformat(),
            data_until=until.isoformat() if until is not None else None,
            unpriced=page.unpriced,
        )

    async def _guarded[T](self, place: Place, read: Callable[[], Awaitable[T]]) -> T:
        try:
            found = await read()
        except Busy as exc:
            raise QueryFailure(FailureCode.BUSY, t("query.queued")) from exc
        except ViewError as exc:
            raise of_views(exc) from exc
        except DbError as exc:
            await self._mark(place, exc)
            shown = place.conn.shown if place.conn is not None else t("source.metrics")
            raise of_source(exc, shown) from exc
        await self._mark(place, None)
        return found

    async def _mark(self, place: Place, exc: DbError | None) -> None:
        if place.conn is None or (exc is not None and exc.kind not in DOWN):
            return
        connections = self.reader.connections
        try:
            if exc is None:
                await connections.mark_reachable(place.conn)
            else:
                refused = exc.kind is DbErrorKind.AUTH_FAILED
                status = ConnStatus.AUTH_FAILED if refused else ConnStatus.UNREACHABLE
                await connections.mark_failure(place.conn, status, exc.message)
        except Exception:
            logger.warning("记录数据源的连接状态失败", exc_info=True)


def _told(labels: Sequence[Scalar]) -> str:
    return " · ".join(str(v) for v in labels if v is not None)
