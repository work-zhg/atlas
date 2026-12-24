"""QueryService：取数的唯一入口（c4-model/report/code-query.html）。

    ① 能看吗        公开的直接过；私有的看授权快照（身份与权限）
    ② 核对字段      用到的字段、指标在不在、有没有失效；失效直接回原因，不碰库
    ③ 生成 SQL      按分析库的方言；值走参数；LIMIT 条数 + 1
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
)
from ..datasets import (
    DatasetDef,
    DatasetService,
    DataType,
    ExprError,
    MetricExpr,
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
    Scalar,
    StructuredQuery,
)
from .validator import QueryValidator

__all__ = ["QueryService", "TrialError", "TrialResult", "TrialValue"]

logger = logging.getLogger(__name__)

#: 指标试算：按维度最多列多少组
TRIAL_GROUPS = 50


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
    ) -> None:
        self.access = access
        self.datasets = datasets
        self.connections = connections
        self.cache = cache
        self._params = params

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
        by_day = defn.time_grain == TimeGrain.DAY.value
        return q.model_copy(
            update={
                "dims": [DimRef(field=defn.time_field, grain="day" if by_day else "month")],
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
        dialect = self.connections.runner.dialect(conn.kind)
        compiled = SqlCompiler.compile(defn, q, conditions, dialect, conn.spec(), limit=q.limit)

        async def run() -> QueryResult:
            return await self._execute(conn, defn, compiled, q.limit, system)

        payload = {
            "q": q.model_dump(mode="json"),
            "c": [c.model_dump(mode="json") for c in conditions],
            "limit": q.limit,
        }
        result, cached = await self.cache.get_or_run(
            caller.tenant_uuid,
            defn.dataset_uuid,
            defn.version,
            payload,
            run,
            ttl_s=system.cache_ttl_s,
            wait_s=float(conn.limits().clamp(system).timeout_s + 5),
            refresh=refresh,
            dump=lambda r: r.model_dump(mode="json"),
            load=QueryResult.model_validate,
        )
        if cached:
            result = result.model_copy(update={"cached": True})
        return result

    async def _execute(
        self, conn: Any, defn: DatasetDef, compiled: Compiled, limit: int, system: Params
    ) -> QueryResult:
        started = time.monotonic()
        try:
            rows = await self.connections.runner.run(
                conn, compiled.sql, compiled.params, system=system
            )
        except Busy as exc:
            raise QueryFailure(
                FailureCode.BUSY, "排队中：这个分析库同时在查的数量满了，前面的查完就轮到这张图"
            ) from exc
        except DbError as exc:
            raise await self._translate(conn, defn, exc) from exc
        data = [[jsonable(v) for v in r[: compiled.width]] for r in rows.rows]
        truncated = len(data) > limit
        logger.debug("取数 %s 行，%.0f ms", len(data), (time.monotonic() - started) * 1000)
        return QueryResult(
            columns=compiled.columns,
            rows=data[:limit],
            truncated=truncated,
            limit=limit,
            cached=False,
            fetched_at=utcnow().isoformat(),
        )

    async def _translate(self, conn: Any, defn: DatasetDef, exc: DbError) -> QueryFailure:
        if exc.kind is DbErrorKind.TIMEOUT:
            return QueryFailure(FailureCode.TIMEOUT, "数据太多，加个筛选再试")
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
        self, caller: Caller, dataset_uuid: UUID, expr_text: str, by: str | None = None
    ) -> TrialResult:
        """用还没保存的表达式算整体值和按一个维度的值（最多 50 组），不缓存。
        写错了返回 error 和位置。"""
        system = await self._params()
        defn = await self._readable(caller, dataset_uuid)
        try:
            expr = MetricExpr.parse(expr_text, list(defn.fields.values()))
        except ExprError as exc:
            return TrialError(ok=False, error=exc.message, pos=exc.pos)
        lost = [c for c in expr.cols if c in defn.missing]
        if lost:
            return TrialError(
                ok=False,
                error=f"{'、'.join(defn.label(c) for c in lost)} 在分析库里找不到了",
                pos=0,
            )
        conn = await self.connection(defn)
        dialect = self.connections.runner.dialect(conn.kind)
        total_q = StructuredQuery(dataset=dataset_uuid, limit=1)
        compiled = SqlCompiler.compile(
            defn, total_q, [], dialect, conn.spec(), limit=1, extra_metrics=[("试算", expr)]
        )
        total = await self._execute(conn, defn, compiled, 1, system)
        value = total.rows[0][0] if total.rows else None
        groups: list[list[Scalar]] = []
        if by:
            f = defn.fields.get(by)
            if f is None or f.kind == "number" or by in defn.missing:
                return TrialError(ok=False, error=f"不能按 {by} 分组试算", pos=0)
            by_q = StructuredQuery(
                dataset=dataset_uuid, dims=[DimRef(field=by)], limit=TRIAL_GROUPS
            )
            compiled = SqlCompiler.compile(
                defn,
                by_q,
                [],
                dialect,
                conn.spec(),
                limit=TRIAL_GROUPS,
                extra_metrics=[("试算", expr)],
            )
            groups = (await self._execute(conn, defn, compiled, TRIAL_GROUPS, system)).rows
        number = float(value) if isinstance(value, int | float) else None
        return TrialValue(
            ok=True,
            value=value,
            groups=groups,
            suggested_type=DataType(suggest_type(expr, number, list(defn.fields.values()))),
            warnings=list(expr.warnings),
            expr=expr.text(),
            display=expr.display({c: f.label for c, f in defn.fields.items()}),
        )
