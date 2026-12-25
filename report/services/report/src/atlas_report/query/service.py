"""QueryService：取数的唯一入口（c4-model/report/code-query.html）。

    ① 能看吗        公开的直接过；私有的看授权快照（身份与权限）
    ② 核对字段      用到的字段、指标在不在、有没有失效；失效直接回原因，不碰库
    ③ 生成查询      按分析库的方言生成 SQL，值走参数，LIMIT 条数 + 1；指标库生成 PromQL
    ④ 缓存与合并    按企业 + 数据集 + 版本 + 定义 + 条件；同一条查询同时只查一次
    ⑤ 只读执行      占槽位、只读、超时（分析库领域）

看板上的图（看板领域先绑定筛选）、编辑器里没保存的图、导出、第二期智能体都走 run：同一套权限、
口径、行数上限和超时。取不到数抛 QueryFailure（不是报错），入口回 200 和原因。

★ 库里报「字段不存在」：马上让数据集核对表结构（第三个核对时机），这一次回「字段已变」。
"""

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

#: 指标试算：按维度最多列多少组
TRIAL_GROUPS = 50
#: 数据集预览给几行
PREVIEW_ROWS = 50
#: 指标库的结果最多缓存多久（秒）：看板开着每 30 秒刷新一次，缓存久了刷新也没用
PROMQL_TTL_S = 15

#: 取回来的行，和有没有超过上限
_Page = tuple[list[list[Scalar]], bool]


@dataclass(frozen=True)
class _Plan:
    """准备好的一次取数：SQL 和 PromQL 从这里往后都一样（缓存、排队、报错）。"""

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
    #: [维度的值, 指标的值]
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
        """now：平台时区的现在（指标库按它定「最近一小时」、按它对齐格子）。"""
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
            # ★ 一格多宽按看多久自动定，做图的人算不出有几行：按图上设的行数截，要 5 条线会只剩
            #   3 条。这里只管平台的上限，想少画几条用 top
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
                    main.compare_note = "对比期没有数据"
        return main

    def spark(self, q: StructuredQuery, defn: DatasetDef) -> StructuredQuery | None:
        """指标卡的迷你趋势：第一个指标按数据集的时间字段分组。"""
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
            raise QueryFailure(FailureCode.DATASET_DELETED, "用到的数据集已被删除")
        try:
            await self.access.can_read(caller, defn.ref())
        except NoDataPermission as exc:
            raise QueryFailure(FailureCode.NO_PERMISSION, exc.message, **exc.details) from exc
        return defn

    async def connection(self, defn: DatasetDef) -> Connection:
        """数据集所在的分析库。撤销了的在这里就拦下，不看缓存：停用之后，缓存里的数也不再给。"""
        conn = await self.connections.repo.get(defn.conn_uuid)
        if conn is None:
            raise QueryFailure(FailureCode.CONNECTION_DELETED, "数据集所属的分析库已被删除")
        if conn.revoked:
            raise QueryFailure(
                FailureCode.CONNECTION_REVOKED,
                f"平台停用了分析库「{conn.name}」，取不到数了",
                connection=conn.name,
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
            result = result.model_copy(update={"cached": True})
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
        """怎么查：两种来源从这里往下才不一样。extra：指标试算时还没保存的那一个。"""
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
            extra_metrics=[("试算", extra)] if extra is not None else [],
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
        started = time.monotonic()
        try:
            rows, truncated = await plan.fetch()
        except Busy as exc:
            raise QueryFailure(
                FailureCode.BUSY, "排队中：这个分析库同时在查的数量满了，前面的查完就轮到这张图"
            ) from exc
        except DbError as exc:
            raise await self._translate(conn, defn, exc) from exc
        logger.debug("取数 %s 行，%.0f ms", len(rows), (time.monotonic() - started) * 1000)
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
            return QueryFailure(FailureCode.TIMEOUT, "数据太多，加个筛选再试")
        if exc.kind is DbErrorKind.BAD_QUERY:
            return QueryFailure(FailureCode.METRIC_BROKEN, f"指标算不出来：{exc.message[:300]}")
        if exc.kind in (DbErrorKind.MISSING_COLUMN, DbErrorKind.MISSING_TABLE):
            diff = None
            try:
                diff = await self.datasets.check_schema(defn.dataset_uuid, reason="取数报错")
            except Exception:
                logger.warning("取数报字段不存在后核对表结构失败", exc_info=True)
            missing = list(diff.missing) if diff else ([exc.column] if exc.column else [])
            names = "、".join(f"『{defn.label(c)}』" for c in missing) or "用到的字段"
            return QueryFailure(
                FailureCode.FIELD_CHANGED, f"字段已变：{names}在分析库里找不到了", fields=missing
            )
        if exc.kind in (DbErrorKind.UNREACHABLE, DbErrorKind.AUTH_FAILED, DbErrorKind.NO_DATABASE):
            status = (
                ConnStatus.AUTH_FAILED
                if exc.kind is DbErrorKind.AUTH_FAILED
                else ConnStatus.UNREACHABLE
            )
            try:
                await self.connections.mark_failure(conn, status, exc.message)
            except Exception:
                logger.warning("记录分析库连不上失败", exc_info=True)
            return QueryFailure(
                FailureCode.UNREACHABLE,
                f"数据暂时取不到：分析库「{conn.name}」连不上",
                connection=conn.name,
            )
        logger.warning("取数失败（%s）：%s", defn.name, exc.message)
        return QueryFailure(FailureCode.FAILED, "取数失败，请稍后再试", reason=exc.message[:300])

    # ── 指标试算

    async def trial(
        self,
        caller: Caller,
        dataset_uuid: UUID,
        expr_text: str,
        by: str | None = None,
        *,
        rollup: Rollup | None = None,
    ) -> TrialResult:
        """用还没保存的表达式算整体值和按一个维度的值（最多 50 组），不缓存。
        写错了返回 error 和位置。rollup：PromQL 的指标怎么汇总。"""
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
                error=f"{'、'.join(defn.label(c) for c in lost)} 在分析库里找不到了",
                pos=0,
            )
        if by:
            f = defn.fields.get(by)
            if f is None or f.kind is FieldKind.NUMBER or by in defn.missing:
                return TrialError(ok=False, error=f"不能按 {by} 分组试算", pos=0)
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
            if exc.code is FailureCode.METRIC_BROKEN:  # PromQL 写错了：和表达式写错一样当场说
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

    # ── 数据集预览

    async def preview(
        self, caller: Caller, dataset_uuid: UUID
    ) -> tuple[list[str], list[list[Scalar]]]:
        """前 50 行 → (列, 行)。从表建的是没聚合的明细，隐藏的字段也列出来（预览本来就要能看
        数据）；指标库的是每组标签现在的值。"""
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
            raise QueryFailure(FailureCode.FIELD_CHANGED, "字段都在分析库里找不到了")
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
    # 名字和 PromQL 里都看不出单位：0 到 1 之间的小数多半是占比，其余先当小数
    ratio = value is not None and 0 < value < 1
    return DataType.PERCENT if ratio else DataType.DECIMAL
