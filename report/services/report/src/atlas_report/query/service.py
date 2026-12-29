from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, TypedDict
from uuid import UUID

from atlas_base import utcnow

from ..access import AccessControl, Caller, NoDataPermission
from ..connections import (
    Busy,
    Connection,
    ConnectionService,
    ConnStatus,
    DbError,
    DbErrorKind,
    PromSession,
    Series,
)
from ..datasets import (
    DatasetDef,
    DatasetService,
    DatasetSource,
    DataType,
    ExprError,
    FieldDef,
    FieldKind,
    MetricExpr,
    PromExpr,
    Rollup,
    TimeGrain,
    suggest_type,
)
from ..i18n import t
from ..params import Params
from .cache import ResultCache, jsonable
from .compare import ComparePeriod
from .compiler import Compiled, SqlCompiler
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

__all__ = ["QueryService", "TrialError", "TrialResult", "TrialValue"]

logger = logging.getLogger(__name__)

TRIAL_GROUPS = 50
PREVIEW_ROWS = 50
PROMQL_TTL_S = 15

_Page = tuple[list[list[Scalar]], bool]


@dataclass(frozen=True)
class _Plan:
    columns: list[ResultColumn]
    cache_key: dict[str, Any]
    ttl_s: int
    fetch: Callable[[], Awaitable[_Page]]


class TrialError(TypedDict):
    """算不了：为什么、错在表达式的第几个字符。"""

    ok: Literal[False]
    error: str
    pos: int


class TrialValue(TypedDict):
    """试算结果：整体的值、按一个维度的值、推荐的数据类型、提醒。"""

    ok: Literal[True]
    value: Scalar
    groups: list[list[Scalar]]
    suggested_type: DataType
    warnings: list[str]
    expr: str
    display: str


TrialResult = TrialError | TrialValue


class QueryService:
    def __init__(
        self,
        access: AccessControl,
        datasets: DatasetService,
        connections: ConnectionService,
        cache: ResultCache,
        params: Callable[[], Awaitable[Params]],
        now: Callable[[], datetime],
    ) -> None:
        self.access = access
        self.datasets = datasets
        self.connections = connections
        self.cache = cache
        self._params = params
        self._now = now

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
        defn = await self._readable(caller, q.dataset)
        QueryValidator.check(q, conditions, defn, row_limit=system.row_limit)
        if defn.source is DatasetSource.PROMQL and any(d.field == defn.time_field for d in q.dims):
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
        return await self._readable(caller, dataset_uuid)

    async def _readable(self, caller: Caller, dataset_uuid: UUID) -> DatasetDef:
        defn = await self.datasets.definition(dataset_uuid)
        if defn is None:
            raise QueryFailure(FailureCode.DATASET_DELETED, t("dataset.deleted"))
        try:
            await self.access.can_read(caller, defn.ref())
        except NoDataPermission as exc:
            raise QueryFailure(FailureCode.NO_PERMISSION, exc.message, **exc.details) from exc
        return defn

    async def connection(self, defn: DatasetDef) -> Connection:
        conn = await self.connections.repo.get(defn.conn_uuid)
        if conn is None:
            raise QueryFailure(FailureCode.CONNECTION_DELETED, t("source.deleted"))
        if conn.revoked:
            raise QueryFailure(
                FailureCode.CONNECTION_REVOKED,
                t("query.sourceStopped", name=conn.shown),
                connection=conn.shown,
            )
        return conn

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
        conn = await self.connection(defn)
        plan = self._plan(conn, defn, q, conditions, system)

        async def run() -> QueryResult:
            return await self._execute(conn, defn, plan, q.limit)

        await self.connections.release_session()
        result, cached = await self.cache.get_or_run(
            caller.tenant_uuid,
            defn.dataset_uuid,
            defn.version,
            {"q": q.model_dump(mode="json"), **plan.cache_key},
            run,
            ttl_s=plan.ttl_s,
            wait_s=float(conn.limits().clamp(system).timeout_s + 5),
            refresh=refresh,
            dump=lambda r: r.model_dump(mode="json"),
            load=QueryResult.model_validate,
        )
        if cached:
            result = result.model_copy(update={"cached": True, "columns": plan.columns})
        return result

    def _plan(
        self,
        conn: Connection,
        defn: DatasetDef,
        q: StructuredQuery,
        conditions: list[Condition],
        system: Params,
        *,
        extra: MetricExpr | PromExpr | None = None,
    ) -> _Plan:
        if defn.source is DatasetSource.PROMQL:
            assert extra is None or isinstance(extra, PromExpr)
            prom = PromCompiler.compile(defn, q, conditions, self._now(), extra=extra)
            return self._promql(conn, prom, q, system)
        assert extra is None or isinstance(extra, MetricExpr)
        sql = SqlCompiler.compile(
            defn,
            q,
            conditions,
            self.connections.runner.dialect(conn.kind),
            conn.spec(),
            limit=q.limit,
            extra_metrics=[(t("query.trial"), extra)] if extra is not None else [],
        )
        return self._sql(conn, sql, q, conditions, system)

    def _sql(
        self,
        conn: Connection,
        compiled: Compiled,
        q: StructuredQuery,
        conditions: list[Condition],
        system: Params,
    ) -> _Plan:
        async def fetch() -> _Page:
            rows = await self.connections.runner.run(
                conn, compiled.sql, compiled.params, system=system
            )
            data = [[jsonable(v) for v in r[: compiled.width]] for r in rows.rows]
            return data[: q.limit], len(data) > q.limit

        key = {"c": [c.model_dump(mode="json") for c in conditions], "limit": q.limit}
        return _Plan(compiled.columns, key, system.cache_ttl_s, fetch)

    def _promql(
        self, conn: Connection, plan: PromPlan, q: StructuredQuery, system: Params
    ) -> _Plan:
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

        async def fetch() -> _Page:
            series = await self.connections.runner.query(conn, ask, system=system)
            return plan.rows(series, q)

        return _Plan(plan.columns, plan.cache_key, min(PROMQL_TTL_S, system.cache_ttl_s), fetch)

    async def _execute(
        self, conn: Connection, defn: DatasetDef, plan: _Plan, limit: int
    ) -> QueryResult:
        await self.connections.release_session()
        started = time.monotonic()
        try:
            rows, truncated = await plan.fetch()
        except Busy as exc:
            raise QueryFailure(FailureCode.BUSY, t("query.queued")) from exc
        except DbError as exc:
            raise await self._translate(conn, defn, exc) from exc
        logger.debug("取数 %s 行，%.0f ms", len(rows), (time.monotonic() - started) * 1000)
        try:
            await self.connections.mark_reachable(conn)
        except Exception:
            logger.warning("记录数据源恢复失败", exc_info=True)
        return QueryResult(
            columns=plan.columns,
            rows=rows,
            truncated=truncated,
            limit=limit,
            cached=False,
            fetched_at=utcnow().isoformat(),
        )

    async def _translate(self, conn: Any, defn: DatasetDef, exc: DbError) -> QueryFailure:
        if exc.kind in (DbErrorKind.TIMEOUT, DbErrorKind.TOO_LARGE):
            return QueryFailure(FailureCode.TIMEOUT, t("query.tooMuch"))
        if exc.kind is DbErrorKind.BAD_QUERY:
            return QueryFailure(
                FailureCode.METRIC_BROKEN, t("query.metricFailed", problem=exc.message)
            )
        if exc.kind in (DbErrorKind.MISSING_COLUMN, DbErrorKind.MISSING_TABLE):
            diff = None
            try:
                diff = await self.datasets.check_schema(defn.dataset_uuid, reason="取数报错")
            except Exception:
                logger.warning("取数报字段不存在后核对表结构失败", exc_info=True)
            missing = list(diff.missing) if diff else ([exc.column] if exc.column else [])
            gone = (
                t("query.fieldsGone", fields=[defn.label(c) for c in missing])
                if missing
                else t("query.allGone")
            )
            return QueryFailure(FailureCode.FIELD_CHANGED, gone, fields=missing)
        if exc.kind in (DbErrorKind.UNREACHABLE, DbErrorKind.AUTH_FAILED, DbErrorKind.NO_DATABASE):
            status = (
                ConnStatus.AUTH_FAILED
                if exc.kind is DbErrorKind.AUTH_FAILED
                else ConnStatus.UNREACHABLE
            )
            try:
                await self.connections.mark_failure(conn, status, exc.message)
            except Exception:
                logger.warning("记录数据源连不上失败", exc_info=True)
            return QueryFailure(
                FailureCode.UNREACHABLE,
                t("query.sourceDown", name=conn.shown),
                connection=conn.shown,
            )
        logger.warning("取数失败（%s）：%s", defn.name, exc.message)
        return QueryFailure(FailureCode.FAILED, t("query.failed"), reason=exc.message)

    async def trial(
        self,
        caller: Caller,
        dataset_uuid: UUID,
        expr_text: str,
        by: str | None = None,
        *,
        rollup: Rollup | None = None,
    ) -> TrialResult:
        system = await self._params()
        defn = await self._readable(caller, dataset_uuid)
        fields = list(defn.fields.values())
        try:
            expr: MetricExpr | PromExpr = (
                PromExpr.parse(expr_text, rollup or Rollup.MAX)
                if defn.source is DatasetSource.PROMQL
                else MetricExpr.parse(expr_text, fields)
            )
        except ExprError as exc:
            return TrialError(ok=False, error=exc.message, pos=exc.pos)
        lost = [c for c in expr.cols if c in defn.missing]
        if lost:
            return TrialError(
                ok=False,
                error=t("query.fieldsGone", fields=[defn.label(c) for c in lost]),
                pos=0,
            )
        if by:
            f = defn.fields.get(by)
            if f is None or f.kind is FieldKind.NUMBER or by in defn.missing:
                return TrialError(ok=False, error=t("query.badGroup", field=by), pos=0)
        conn = await self.connection(defn)

        async def values(q: StructuredQuery) -> list[list[Scalar]]:
            plan = self._plan(conn, defn, q, [], system, extra=expr)
            return (await self._execute(conn, defn, plan, q.limit)).rows

        try:
            total = await values(StructuredQuery(dataset=dataset_uuid, limit=1))
            groups = (
                await values(
                    StructuredQuery(
                        dataset=dataset_uuid, dims=[DimRef(field=by)], limit=TRIAL_GROUPS
                    )
                )
                if by
                else []
            )
        except QueryFailure as exc:
            if exc.code is FailureCode.METRIC_BROKEN:
                return TrialError(ok=False, error=exc.message, pos=0)
            raise
        value = total[0][0] if total else None
        number = float(value) if isinstance(value, int | float) else None
        return TrialValue(
            ok=True,
            value=value,
            groups=groups,
            suggested_type=_suggest(expr, number, fields),
            warnings=list(expr.warnings),
            expr=expr.text(),
            display=expr.display({c: f.label for c, f in defn.fields.items()}),
        )

    async def preview(
        self, caller: Caller, dataset_uuid: UUID
    ) -> tuple[list[str], list[list[Scalar]]]:
        defn = await self._readable(caller, dataset_uuid)
        conn = await self.connection(defn)
        system = await self._params()
        if defn.source is DatasetSource.PROMQL:
            q = StructuredQuery(
                dataset=dataset_uuid,
                dims=[DimRef(field=c) for c in defn.fields if c != defn.time_field],
                metrics=[m for m, d in defn.metrics.items() if d.expr is not None],
                limit=PREVIEW_ROWS,
            )
            result = await self._execute(
                conn, defn, self._plan(conn, defn, q, [], system), PREVIEW_ROWS
            )
            return [c.field or c.label for c in result.columns], result.rows
        dialect = self.connections.runner.dialect(conn.kind)
        w = dialect.writer()
        cols = [code for code in defn.fields if code not in defn.missing]
        if not cols:
            raise QueryFailure(FailureCode.FIELD_CHANGED, t("query.allGone"))
        order = f" ORDER BY {w.quote(defn.time_field)} DESC" if defn.time_field in cols else ""
        sql = (
            f"SELECT {', '.join(w.quote(c) for c in cols)} "
            f"FROM {dialect.table_ref(conn.spec(), defn.table)}{order} LIMIT {PREVIEW_ROWS}"
        )

        async def fetch() -> _Page:
            rows = await self.connections.runner.run(conn, sql, w.params, system=system)
            return [[jsonable(v) for v in r] for r in rows.rows], False

        plan = _Plan([], {}, 0, fetch)
        return cols, (await self._execute(conn, defn, plan, PREVIEW_ROWS)).rows


def _suggest(expr: MetricExpr | PromExpr, value: float | None, fields: list[FieldDef]) -> DataType:
    if isinstance(expr, MetricExpr):
        return DataType(suggest_type(expr, value, fields))
    ratio = value is not None and 0 < value < 1
    return DataType.PERCENT if ratio else DataType.DECIMAL
