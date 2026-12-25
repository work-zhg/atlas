"""DatasetService：数据集的唯一入口（c4-model/report/code-datasets.html）。

    建      从本企业分析库的一张表建：按库里的类型和注释预填字段，勾上的数值字段建成 SUM 指标；
            默认私有，所以登记到用户中心（所有者是建的人）
            指标库没有表：从一句 PromQL 建，字段是结果带的标签
    改      字段（显示名、类型、隐藏、排序依据）、时间字段和粒度、名称说明；口径变了版本号 + 1
    指标    名称 + 数据类型 + 表达式；保存前解析校验，用到的字段不能是失效的
            PromQL 的保存前到指标库里真的查一次，结果里新出现的标签加成字段
    谁能看  改成私有：登记；改成公开：注销，授权随之删掉
    核对    （从表建的）和库里的表结构比：缺的标「字段已变」，新的提示加入或忽略，改回来自动恢复
    删字段  连同用到它的指标；受影响的图表由看板领域回答（入口去问）

建、改、删都只有报表管理员能做，入口先判；这里只管规则。系统预置的谁都不能改、不能删。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from uuid import UUID

from atlas_base import uuid7
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, Caller, Visibility
from ..connections import (
    Connection,
    ConnectionService,
    DbError,
    DbErrorKind,
    label_from_comment,
)
from ..errors import Conflict, Forbidden, Invalid, NotFound, SourceUnreachable
from .expr import ExprError, MetricExpr
from .model import (
    Dataset,
    DatasetDef,
    DatasetField,
    DatasetSource,
    DataType,
    FieldKind,
    Metric,
    TimeGrain,
    kind_of,
)
from .promql import TIME_FIELD, PromExpr, Rollup, labels_of
from .repository import DatasetFilter, DatasetRepository
from .schema import SchemaDiff, SchemaSnapshot

__all__ = [
    "DatasetCreate",
    "DatasetPatch",
    "DatasetService",
    "FieldPatch",
    "MetricDraft",
    "PromqlCreate",
]

logger = logging.getLogger(__name__)


@dataclass
class DatasetCreate:
    conn_uuid: UUID
    table: str
    name: str | None = None
    description: str | None = None
    visibility: Visibility = Visibility.PRIVATE
    time_field: str | None = None
    time_grain: TimeGrain | None = None
    #: 建成 SUM 指标的数值字段；None = 全部数值字段
    metric_columns: list[str] | None = None


@dataclass
class FieldPatch:
    code: str
    label: str
    kind: FieldKind
    hidden: bool = False
    order_by: str | None = None


@dataclass
class DatasetPatch:
    name: str
    description: str | None
    time_field: str | None
    time_grain: TimeGrain | None
    #: 给了就整份替换字段设置（只能改已有字段，不能加删列）
    fields: list[FieldPatch] | None = None


@dataclass
class MetricDraft:
    name: str
    data_type: DataType
    expr: str
    description: str | None = None
    #: 为空 = 新建
    metric_uuid: UUID | None = None
    #: PromQL 的指标必填：几条线、几个采样怎么合成一个数
    rollup: Rollup | None = None
    extra: dict[str, object] = field(default_factory=dict)


@dataclass
class PromqlCreate:
    conn_uuid: UUID
    name: str
    #: 第一个指标；其余的建好以后在数据集里加
    metric: MetricDraft
    description: str | None = None
    visibility: Visibility = Visibility.PRIVATE


class DatasetService:
    def __init__(
        self, session: AsyncSession, connections: ConnectionService, access: AccessControl
    ) -> None:
        self.session = session
        self.repo = DatasetRepository(session)
        self.connections = connections
        self.access = access

    # ── 查

    async def page(
        self, flt: DatasetFilter, *, newest: bool = False, offset: int = 0, limit: int = 20
    ) -> tuple[list[Dataset], int]:
        """→ (这一页, 总数)：默认按名称排；newest 按最近更新排。"""
        return await self.repo.page(flt, newest=newest, offset=offset, limit=limit)

    async def per_connection(self) -> dict[UUID, int]:
        return await self.repo.per_connection()

    async def get(self, dataset_uuid: UUID) -> Dataset:
        ds = await self.repo.get(dataset_uuid)
        if ds is None:
            raise NotFound("DATASET_NOT_FOUND", "数据集不存在或已被删除")
        return ds

    async def definition(self, dataset_uuid: UUID) -> DatasetDef | None:
        """给取数、看板的定义（带版本）。数据集删了返回 None。"""
        ds = await self.repo.get(dataset_uuid)
        return DatasetDef.of(ds) if ds is not None else None

    async def definitions(self, uuids: list[UUID]) -> dict[UUID, DatasetDef]:
        return {d.dataset_uuid: DatasetDef.of(d) for d in await self.repo.many(uuids)}

    # ── 建

    async def create(self, caller: Caller, req: DatasetCreate) -> Dataset:
        conn = await self.connections.get(req.conn_uuid, lock="share")
        try:
            columns = await self.connections.describe_conn(conn, req.table, fresh=True)
        except DbError as exc:
            raise SourceUnreachable(conn.name, exc.message) from exc
        if not columns:
            raise NotFound("TABLE_NOT_FOUND", f"分析库「{conn.name}」里没有表 {req.table}")
        name = (req.name or "").strip() or req.table
        await self._unique_name(name)
        fields = [
            DatasetField(
                code=c.name,
                label=label_from_comment(c.comment, c.name),
                kind=kind_of(c.db_type).value,
                db_type=c.db_type,
                position=i,
            )
            for i, c in enumerate(columns)
        ]
        by_code = {f.code: f for f in fields}
        time_fields = [f.code for f in fields if f.kind == FieldKind.TIME]
        time_field = req.time_field or (time_fields[0] if time_fields else None)
        if time_field is not None and time_field not in time_fields:
            raise Invalid("BAD_TIME_FIELD", f"{time_field} 不是日期类的字段，不能当时间字段")
        numeric = [f.code for f in fields if f.kind == FieldKind.NUMBER]
        chosen = numeric if req.metric_columns is None else req.metric_columns
        metrics: list[Metric] = []
        for i, code in enumerate(c for c in chosen if c in numeric):
            f = by_code[code]
            metrics.append(
                Metric(
                    name=f.label,
                    data_type=(
                        DataType.INTEGER if "int" in f.db_type.lower() else DataType.DECIMAL
                    ).value,
                    expr_text=f"SUM({code})",
                    position=i,
                )
            )
        _unique_metric_names([m.name for m in metrics])
        ds = Dataset(
            dataset_uuid=uuid7(),
            conn_uuid=conn.conn_uuid,
            table_name=req.table,
            name=name,
            description=(req.description or "").strip() or None,
            visibility=req.visibility.value,
            time_field=time_field,
            time_grain=_grain(time_field, req.time_grain),
            schema_snapshot=SchemaSnapshot.of(columns).columns,
            schema_missing=[],
            schema_added=[],
            schema_ignored=[],
            created_by=caller.operator_uid,
            row_version=1,
        )
        ds.fields = fields
        ds.metrics = metrics
        for f in fields:
            f.dataset_uuid = ds.dataset_uuid
        for m in metrics:
            m.dataset_uuid = ds.dataset_uuid
        return await self._added(caller, ds)

    async def create_from_promql(self, caller: Caller, req: PromqlCreate) -> Dataset:
        conn = await self.connections.get(req.conn_uuid, lock="share")
        name = req.name.strip()
        if not name:
            raise Invalid("NAME_REQUIRED", "要填名称")
        await self._unique_name(name)
        ds = Dataset(
            dataset_uuid=uuid7(),
            conn_uuid=conn.conn_uuid,
            source=DatasetSource.PROMQL.value,
            table_name="",
            name=name,
            description=(req.description or "").strip() or None,
            visibility=req.visibility.value,
            time_field=TIME_FIELD,
            time_grain=TimeGrain.MINUTE.value,
            schema_snapshot=[],
            schema_missing=[],
            schema_added=[],
            schema_ignored=[],
            created_by=caller.operator_uid,
            row_version=1,
        )
        ds.fields = [
            DatasetField(
                dataset_uuid=ds.dataset_uuid,
                code=TIME_FIELD,
                label="时间",
                kind=FieldKind.TIME.value,
                position=0,
            )
        ]
        ds.metrics = []
        await self._fill_metric(ds, conn, req.metric)
        return await self._added(caller, ds)

    async def _added(self, caller: Caller, ds: Dataset) -> Dataset:
        self.repo.add(ds)
        await self.repo.save()
        if ds.visibility == Visibility.PRIVATE.value:
            # 用户中心失败整个新建回滚（请求事务没提交），不会出现没人能看的私有数据集
            await self.access.register(caller, ds.dataset_uuid, ds.name)
        return ds

    # ── 改

    async def update(
        self, caller: Caller, dataset_uuid: UUID, patch: DatasetPatch, *, expected_version: int
    ) -> Dataset:
        ds = await self._editable(dataset_uuid, expected_version)
        old_name = ds.name
        name = patch.name.strip()
        if not name:
            raise Invalid("NAME_REQUIRED", "要填名称")
        if name != ds.name:
            await self._unique_name(name)
        if patch.fields is not None:
            self._apply_fields(ds, patch.fields)
        kinds = {f.code: f.kind for f in ds.fields}
        if patch.time_field is not None and kinds.get(patch.time_field) != FieldKind.TIME:
            raise Invalid("BAD_TIME_FIELD", "时间字段要选类型是「时间」的字段")
        ds.name = name
        ds.description = (patch.description or "").strip() or None
        if ds.from_promql:
            if patch.time_field != TIME_FIELD:
                raise Invalid("BAD_TIME_FIELD", "指标库的数据集，时间字段固定是采样时间")
        else:
            ds.time_field = patch.time_field
            ds.time_grain = _grain(patch.time_field, patch.time_grain)
        self._check_metrics(ds)
        ds.touch()
        await self.repo.save()
        if name != old_name and ds.visibility == Visibility.PRIVATE.value:
            await self.access.rename(caller, ds.dataset_uuid, name)
        return ds

    def _apply_fields(self, ds: Dataset, patches: list[FieldPatch]) -> None:
        by_code = {p.code: p for p in patches}
        unknown = set(by_code) - {f.code for f in ds.fields}
        if unknown:
            raise Invalid("UNKNOWN_FIELD", f"数据集里没有字段：{'、'.join(sorted(unknown))}")
        labels: set[str] = set()
        for f in ds.fields:
            p = by_code.get(f.code)
            if p is None:
                continue
            if ds.from_promql and (p.kind != f.kind or p.order_by):
                raise Invalid("FIELD_KIND_FIXED", "指标库的数据集，字段只能改显示名和隐藏")
            label = p.label.strip() or f.code
            if label in labels:
                raise Invalid("DUPLICATE_LABEL", f"两个字段都叫「{label}」：显示名不能重复")
            labels.add(label)
            if p.order_by and p.order_by not in {x.code for x in ds.fields}:
                raise Invalid("UNKNOWN_FIELD", f"排序依据 {p.order_by} 不是这个数据集的字段")
            f.label, f.kind, f.hidden, f.order_by = label, p.kind.value, p.hidden, p.order_by

    def _check_metrics(self, ds: Dataset) -> None:
        """改了字段类型后，指标还得算得出来（比如把被求和的字段改成维度就不行）。"""
        broken = []
        for m in ds.metrics:
            try:
                m.expr(ds.fields)
            except ExprError as exc:
                broken.append(f"「{m.name}」：{exc.message}")
        if broken:
            raise Invalid(
                "METRICS_BROKEN", "这样改以后有指标算不出来：" + "；".join(broken), metrics=broken
            )

    async def put_metric(
        self, dataset_uuid: UUID, draft: MetricDraft, *, expected_version: int
    ) -> Metric:
        ds = await self._editable(dataset_uuid, expected_version)
        conn = await self.connections.get(ds.conn_uuid) if ds.from_promql else None
        metric = await self._fill_metric(ds, conn, draft)
        ds.touch()
        await self.repo.save()
        return metric

    async def _fill_metric(
        self, ds: Dataset, conn: Connection | None, draft: MetricDraft
    ) -> Metric:
        """核对一个指标、写进数据集（还没存）。conn：指标库，从表建的数据集不用给。"""
        name = draft.name.strip()
        if not name:
            raise Invalid("NAME_REQUIRED", "指标要有名称")
        expr = (
            self._table_expr(ds, draft)
            if conn is None
            else await self._promql_expr(ds, conn, draft)
        )
        metric = ds.metric(draft.metric_uuid) if draft.metric_uuid else None
        if draft.metric_uuid and metric is None:
            raise NotFound("METRIC_NOT_FOUND", "指标不存在或已被删除")
        if any(m.name == name and m is not metric for m in ds.metrics):
            raise Conflict("NAME_TAKEN", f"这个数据集里已经有叫「{name}」的指标了")
        if metric is None:
            metric = Metric(
                dataset_uuid=ds.dataset_uuid,
                position=max((m.position for m in ds.metrics), default=-1) + 1,
            )
            ds.metrics.append(metric)
        metric.name = name
        metric.data_type = draft.data_type.value
        metric.expr_text = expr.text()
        metric.rollup = expr.rollup.value if isinstance(expr, PromExpr) else None
        metric.description = (draft.description or "").strip() or None
        return metric

    @staticmethod
    def _table_expr(ds: Dataset, draft: MetricDraft) -> MetricExpr:
        try:
            expr = MetricExpr.parse(draft.expr, ds.fields)
        except ExprError as exc:
            raise Invalid("EXPR_INVALID", exc.message, pos=exc.pos) from exc
        lost = [c for c in expr.cols if c in (ds.schema_missing or [])]
        if lost:
            shown = {f.code: f.label for f in ds.fields}
            labels = "、".join(f"[{shown.get(c, c)}]" for c in lost)
            raise Invalid("FIELD_CHANGED", f"{labels} 在分析库里找不到了，不能用在指标里")
        return expr

    async def _promql_expr(self, ds: Dataset, conn: Connection, draft: MetricDraft) -> PromExpr:
        """到指标库里真的查一次：写错了当场说；结果里新出现的标签加成字段（删过的不加回来）。"""
        if draft.rollup is None:
            raise Invalid("ROLLUP_REQUIRED", "要选汇总方式：几条线放到一起时取最大、平均还是求和")
        try:
            expr = PromExpr.parse(draft.expr, draft.rollup)
            series = await self.connections.sample(conn, expr.promql)
        except ExprError as exc:
            raise Invalid("EXPR_INVALID", exc.message, pos=exc.pos) from exc
        except DbError as exc:
            if exc.kind is DbErrorKind.BAD_QUERY:
                raise Invalid("EXPR_INVALID", f"PromQL 不对：{exc.message}", pos=0) from exc
            raise SourceUnreachable(conn.name, exc.message) from exc
        known = {f.code for f in ds.fields} | set(ds.schema_ignored or [])
        for label in labels_of(series):
            if label not in known:
                ds.fields.append(_label_field(ds, label))
        return expr

    async def remove_metric(
        self, dataset_uuid: UUID, metric_uuid: UUID, *, expected_version: int
    ) -> None:
        """用到它的图会显示「用到的指标已删除」，由图表的主人改。"""
        ds = await self._editable(dataset_uuid, expected_version)
        metric = ds.metric(metric_uuid)
        if metric is None:
            raise NotFound("METRIC_NOT_FOUND", "指标不存在或已被删除")
        ds.metrics.remove(metric)
        ds.touch()
        await self.repo.save()

    async def set_visibility(
        self, caller: Caller, dataset_uuid: UUID, visibility: Visibility, *, expected_version: int
    ) -> Dataset:
        ds = await self._editable(dataset_uuid, expected_version)
        if ds.visibility == visibility.value:
            return ds
        ds.visibility = visibility.value
        ds.touch()
        await self.repo.save()
        if visibility is Visibility.PRIVATE:
            await self.access.register(caller, ds.dataset_uuid, ds.name)
        else:
            await self.access.unregister(caller, ds.dataset_uuid)
        return ds

    # ── 表结构

    def affected_metrics(self, ds: Dataset, code: str) -> list[Metric]:
        out = []
        for m in ds.metrics:
            try:
                cols = m.expr(ds.fields).cols
            except ExprError:
                cols = (code,) if code in m.expr_text else ()
            if code in cols:
                out.append(m)
        return out

    async def remove_field(
        self, dataset_uuid: UUID, code: str, *, expected_version: int
    ) -> list[Metric]:
        """删字段，连同用到它的指标。库里还有这一列的话，记成「已忽略」，不再提示加入。"""
        ds = await self._editable(dataset_uuid, expected_version)
        f = ds.field(code)
        if f is None:
            raise NotFound("FIELD_NOT_FOUND", "字段不存在或已被删除")
        if ds.from_promql and code == TIME_FIELD:
            raise Invalid("BAD_TIME_FIELD", "指标库的数据集，时间字段不能删")
        gone = self.affected_metrics(ds, code)
        for m in gone:
            ds.metrics.remove(m)
        ds.fields.remove(f)
        for other in ds.fields:
            if other.order_by == code:
                other.order_by = None
        if ds.time_field == code:
            ds.time_field, ds.time_grain = None, None
        if code in (ds.schema_missing or []):
            ds.schema_missing = [c for c in ds.schema_missing if c != code]
        else:
            ds.schema_ignored = [*(ds.schema_ignored or []), code]
        ds.touch()
        await self.repo.save()
        return gone

    async def check_schema(self, dataset_uuid: UUID, *, reason: str) -> SchemaDiff | None:
        """和分析库核对表结构。连不上返回 None，标记不变（不能因为连不上就说字段都没了）。
        指标库没有表结构可核对。"""
        ds = await self.get(dataset_uuid)
        if ds.from_promql:
            return None
        conn = await self.connections.repo.get(ds.conn_uuid)
        if conn is None:
            return None
        try:
            columns = await self.connections.describe_conn(conn, ds.table_name, fresh=True)
        except DbError as exc:
            if exc.kind is not DbErrorKind.MISSING_TABLE:
                logger.info("核对表结构时连不上（%s）：%s %s", reason, ds.name, exc.message)
                return None
            columns = []
        result = SchemaSnapshot.of(columns).diff(
            [f.code for f in ds.fields], ds.schema_ignored or []
        )
        await self.repo.record_schema(ds.dataset_uuid, result.missing, result.added)
        if result.changed:
            logger.info(
                "数据集「%s」表结构变了（%s）：缺 %s，新 %s",
                ds.name,
                reason,
                result.missing,
                result.added,
            )
        return result

    async def accept_column(
        self, dataset_uuid: UUID, column: str, *, expected_version: int
    ) -> DatasetField:
        ds = await self._editable(dataset_uuid, expected_version)
        if ds.field(column) is not None:
            raise Conflict("FIELD_EXISTS", "这一列已经在数据集里了")
        if ds.from_promql:
            if column not in (ds.schema_ignored or []):
                raise NotFound("COLUMN_NOT_FOUND", f"没有删过叫 {column} 的标签")
            f = _label_field(ds, column)
            ds.fields.append(f)
            ds.schema_ignored = [c for c in ds.schema_ignored if c != column]
            ds.touch()
            await self.repo.save()
            return f
        conn = await self.connections.get(ds.conn_uuid)
        try:
            columns = await self.connections.describe_conn(conn, ds.table_name, fresh=True)
        except DbError as exc:
            raise SourceUnreachable(conn.name, exc.message) from exc
        col = next((c for c in columns if c.name == column), None)
        if col is None:
            raise NotFound("COLUMN_NOT_FOUND", f"分析库里没有列 {column}")
        f = DatasetField(
            dataset_uuid=ds.dataset_uuid,
            code=col.name,
            label=_free_label(label_from_comment(col.comment, col.name), ds.fields),
            kind=kind_of(col.db_type).value,
            db_type=col.db_type,
            position=max((x.position for x in ds.fields), default=-1) + 1,
        )
        ds.fields.append(f)
        ds.schema_snapshot = SchemaSnapshot(ds.schema_snapshot or []).with_column(col).columns
        ds.schema_added = [c for c in ds.schema_added or [] if c != column]
        ds.schema_ignored = [c for c in ds.schema_ignored or [] if c != column]
        ds.touch()
        await self.repo.save()
        return f

    async def ignore_column(
        self, dataset_uuid: UUID, column: str, *, expected_version: int
    ) -> None:
        ds = await self._editable(dataset_uuid, expected_version)
        ds.schema_ignored = [*(c for c in ds.schema_ignored or [] if c != column), column]
        ds.schema_added = [c for c in ds.schema_added or [] if c != column]
        ds.touch()
        await self.repo.save()

    # ── 删

    async def delete(self, caller: Caller, dataset_uuid: UUID) -> None:
        """有图表在用的不能删：入口先问看板领域。"""
        ds = await self.get(dataset_uuid)
        _own(ds)
        private = ds.visibility == Visibility.PRIVATE.value
        await self.repo.delete(ds)
        if private:
            await self.access.unregister(caller, dataset_uuid)

    # ── 内部

    async def _editable(self, dataset_uuid: UUID, expected_version: int) -> Dataset:
        ds = await self.get(dataset_uuid)
        _own(ds)
        if ds.row_version != expected_version:
            raise Conflict("VERSION_CONFLICT", "这个数据集刚被别人改过，请刷新后再改")
        return ds

    async def _unique_name(self, name: str) -> None:
        if await self.repo.by_name(name) is not None:
            raise Conflict("NAME_TAKEN", f"已经有叫「{name}」的数据集了")


def _own(ds: Dataset) -> None:
    if ds.preset is not None:
        raise Forbidden("PRESET_READONLY", f"「{ds.name}」是系统预置的，不能改，也不能删")


def _label_field(ds: Dataset, label: str) -> DatasetField:
    return DatasetField(
        dataset_uuid=ds.dataset_uuid,
        code=label,
        label=_free_label(label, ds.fields),
        kind=FieldKind.DIMENSION.value,
        position=max((f.position for f in ds.fields), default=-1) + 1,
    )


def _grain(time_field: str | None, chosen: TimeGrain | None) -> str | None:
    """有时间字段就要说清一行是一天还是一个月：猜错了图表按错误的粒度聚合，看不出来。"""
    if time_field is None:
        return None
    if chosen is None or chosen is TimeGrain.MINUTE:
        raise Invalid("TIME_GRAIN_REQUIRED", "要选时间粒度：这张表是按日还是按月的")
    return chosen.value


def _unique_metric_names(names: list[str]) -> None:
    seen: set[str] = set()
    for n in names:
        if n in seen:
            raise Invalid(
                "DUPLICATE_METRIC", f"有两个指标都叫「{n}」：先在库里改注释，或者少勾一个"
            )
        seen.add(n)


def _free_label(label: str, fields: list[DatasetField]) -> str:
    used = {f.label for f in fields}
    if label not in used:
        return label
    i = 2
    while f"{label}{i}" in used:
        i += 1
    return f"{label}{i}"
