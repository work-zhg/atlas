"""PresetInstaller：把预置的看板装进当前企业（部署时跑，python -m atlas_report presets）。

    ① 登记指标库的连接    平台提供的（provider = monitoring），连得上才往下
    ② 数据集              公开：能进报表平台的人都能看
    ③ 看板                已发布；主人是 system

★ 可以重复跑：对照着改库里的，内容没变就不动版本号和更新时间，正看着的人不会被刷新。
★ 编号由企业和编码算出来，第一次装就定死；名字被企业自己的数据集占了就在后面加「（系统预置）」。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID, uuid5

from atlas_base import utcnow
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Visibility
from ..connections import ConnectionDraft, ConnectionService, DbKind, SslMode
from ..dashboards import BoardFilter, Chart, Dashboard, Status
from ..dashboards.repository import DashboardRepository
from ..datasets import (
    TIME_FIELD,
    Dataset,
    DatasetField,
    DatasetRepository,
    DatasetSource,
    FieldKind,
    Metric,
    TimeGrain,
)
from ..query import DimRef, Sort, StructuredQuery
from .spec import PresetBoard, PresetChart, PresetDataset

__all__ = ["PresetInstaller"]

#: 登记连接用的提供方名字
PROVIDER = "monitoring"
#: 预置内容的主人：不是哪个人
SYSTEM = "system"


@dataclass(frozen=True)
class _Ids:
    """同一个企业、同一个编码，永远是同一个编号。"""

    tenant: UUID

    def of(self, *codes: str) -> UUID:
        return uuid5(self.tenant, "/".join(("report-preset", *codes)))

    def metric(self, board: PresetBoard, dataset: str, metric: str) -> UUID:
        return self.of(board.code, "dataset", dataset, metric)


class PresetInstaller:
    def __init__(self, session: AsyncSession, connections: ConnectionService, tenant: UUID) -> None:
        self._session = session
        self._connections = connections
        self._datasets = DatasetRepository(session)
        self._dashboards = DashboardRepository(session)
        self._ids = _Ids(tenant)

    async def install(self, prometheus: str, boards: Sequence[PresetBoard]) -> list[str]:
        """prometheus：指标库的地址（http://主机:端口）。→ 改动了的数据集、看板的名字。"""
        conn = await self._connections.register_provided(PROVIDER, _connection(prometheus))
        changed: list[str] = []
        # 逐个：预置的看板和数据集就这几个
        for board in boards:
            # 逐个：同上
            for spec in board.datasets:
                if await self._dataset(board, spec, conn.conn_uuid):
                    changed.append(spec.name)
            if await self._board(board):
                changed.append(board.name)
        return changed

    async def _dataset(self, board: PresetBoard, spec: PresetDataset, conn: UUID) -> bool:
        uid = self._ids.of(board.code, "dataset", spec.code)
        ds = await self._datasets.get(uid)
        if ds is None:
            taken = await self._datasets.by_name(spec.name) is not None
            ds = Dataset(
                dataset_uuid=uid,
                preset=f"{board.code}/{spec.code}",
                name=f"{spec.name}（系统预置）" if taken else spec.name,
                created_by=SYSTEM,
                schema_snapshot=[],
                schema_missing=[],
                schema_added=[],
                schema_ignored=[],
                row_version=0,
            )
            ds.fields, ds.metrics = [], []
            self._datasets.add(ds)
        ds.conn_uuid = conn
        ds.source, ds.table_name = DatasetSource.PROMQL.value, ""
        ds.description = spec.description
        ds.visibility = Visibility.PUBLIC.value
        ds.time_field, ds.time_grain = TIME_FIELD, TimeGrain.MINUTE.value

        old_fields = {f.code: f for f in ds.fields}
        fields = []
        for i, (code, label) in enumerate({TIME_FIELD: "时间", **spec.labels}.items()):
            f = old_fields.get(code) or DatasetField(dataset_uuid=uid, code=code)
            f.label, f.position = label, i
            f.kind = (FieldKind.TIME if code == TIME_FIELD else FieldKind.DIMENSION).value
            fields.append(f)
        old_metrics = {m.metric_uuid: m for m in ds.metrics}
        metrics = []
        for i, m in enumerate(spec.metrics):
            metric_uuid = self._ids.metric(board, spec.code, m.code)
            row = old_metrics.get(metric_uuid) or Metric(metric_uuid=metric_uuid, dataset_uuid=uid)
            row.name, row.data_type, row.expr_text = m.name, m.data_type.value, m.promql
            row.rollup, row.description, row.position = m.rollup.value, m.description, i
            metrics.append(row)
        return await self._save(ds, (ds.fields, fields), (ds.metrics, metrics))

    async def _board(self, spec: PresetBoard) -> bool:
        uid = self._ids.of(spec.code)
        d = await self._dashboards.get(uid)
        if d is None:
            d = Dashboard(
                dashboard_uuid=uid,
                preset=spec.code,
                owner_uid=SYSTEM,
                style={},
                published_at=utcnow(),
                row_version=0,
            )
            d.charts, d.filters = [], []
            self._session.add(d)
        d.name, d.description, d.group_name = spec.name, spec.description, spec.group
        d.status = Status.PUBLISHED.value

        old_charts = {c.chart_uuid: c for c in d.charts}
        charts = []
        for i, c in enumerate(spec.charts):
            chart_uuid = self._ids.of(spec.code, "chart", c.code)
            chart = old_charts.get(chart_uuid) or Chart(chart_uuid=chart_uuid, dashboard_uuid=uid)
            chart.title, chart.position = c.title, i
            chart.width, chart.height = c.width, c.height
            chart.dataset_uuid = self._ids.of(spec.code, "dataset", c.dataset)
            chart.query, chart.view = self._query(spec, c), self._view(spec, c)
            charts.append(chart)
        old_filters = {f.filter_uuid: f for f in d.filters}
        filters = []
        for i, f in enumerate(spec.filters):
            filter_uuid = self._ids.of(spec.code, "filter", f.code)
            row = old_filters.get(filter_uuid) or BoardFilter(
                filter_uuid=filter_uuid, dashboard_uuid=uid, links={}
            )
            row.kind, row.title, row.field_code = f.kind, f.title, f.field_code
            row.props, row.position = f.props, i
            filters.append(row)
        return await self._save(d, (d.charts, charts), (d.filters, filters))

    def _query(self, board: PresetBoard, c: PresetChart) -> dict[str, Any]:
        return StructuredQuery(
            dataset=self._ids.of(board.code, "dataset", c.dataset),
            dims=[DimRef(field=d) for d in c.dims],
            metrics=[self._ids.metric(board, c.dataset, m) for m in c.metrics],
            sort=Sort(by=c.sort[0], dir=c.sort[1]) if c.sort else None,
            top=c.top,
        ).model_dump(mode="json")

    def _view(self, board: PresetBoard, c: PresetChart) -> dict[str, Any]:
        return {
            "type": c.type,
            "options": c.options(),
            "metric_props": {
                str(self._ids.metric(board, c.dataset, code)): {"label": name}
                for code, name in c.names.items()
            },
        }

    async def _save(self, root: Dataset | Dashboard, *parts: tuple[list[Any], list[Any]]) -> bool:
        """parts：(现在的, 要的)。有一处不一样才存、版本号加一。"""
        changed = self._session.is_modified(root) or root in self._session.new
        for now, wanted in parts:
            modified: Callable[[Any], bool] = self._session.is_modified
            if now != wanted or any(map(modified, wanted)):
                changed = True
            if now != wanted:
                now[:] = wanted
        if changed:
            root.touch()
            await self._session.flush()
        return changed


def _connection(url: str) -> ConnectionDraft:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"指标库的地址要写成 http://主机:端口，现在是 {url}")
    return ConnectionDraft(
        name="平台监控",
        kind=DbKind.PROMETHEUS,
        host=parts.hostname,
        port=parts.port,
        ssl_mode=SslMode.REQUIRE if parts.scheme == "https" else SslMode.DISABLE,
        description="平台自己的指标：主机、容器、每个服务的请求。保留 15 天",
    )
