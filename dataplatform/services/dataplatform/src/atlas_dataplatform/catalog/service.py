from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from atlas_base import uuid7
from atlas_dataviews import Every
from atlas_kmsclient import KmsClient, KmsError

from ..db.session import Sessions
from ..errors import Invalid, NotFound, Unavailable
from ..i18n import t
from ..warehouse import Span, Zone
from .definitions import SNAPSHOT_THIN_AFTER_DAYS, Topics, TransformFile
from .graph import CatalogProblem, TaskDef, TaskGraph
from .inspector import SqlInspector
from .model import (
    Column,
    DataSource,
    Layer,
    ReadMode,
    SourceStatus,
    TableInfo,
    TaskKind,
    Topic,
)
from .policy import ColumnPolicy, SchemaChange
from .reader import ExportManifest, SourceError, SourceReader, SourceSpec
from .repository import CatalogRepository

__all__ = ["CatalogService", "RefreshNote"]

logger = logging.getLogger(__name__)

APPEND_RETENTION_MONTHS = 13

BIZ_DATE = Column("biz_date", "DATE", "业务日期")


@dataclass(frozen=True)
class RefreshNote:
    source: str
    view: str | None
    message: str


class CatalogService:
    def __init__(
        self,
        sessions: Sessions,
        kms: KmsClient,
        topics: Topics,
        *,
        kms_key: str,
        reader: SourceReader | None = None,
    ) -> None:
        self._sessions = sessions
        self._kms = kms
        self._kms_key = kms_key
        self.reader = reader or SourceReader()
        self.topics = topics
        self._inspectors = {f.code: SqlInspector(f) for f in topics.files}

    async def register_source(self, spec: SourceSpec) -> UUID:
        try:
            views = await self.reader.manifest(spec)
        except SourceError as exc:
            raise Invalid(
                "SOURCE_UNREADABLE", t("source.manifestFailed", message=exc.message)
            ) from exc
        if not views:
            raise Invalid("MANIFEST_EMPTY", t("source.emptyManifest", source=spec.code))
        try:
            sealed = await self._kms.encrypt(self._kms_key, spec.password)
        except KmsError as exc:
            raise Unavailable("KMS_UNAVAILABLE", t("kms.unavailable")) from exc
        async with self._sessions() as s, s.begin():
            source_uuid = await CatalogRepository(s).save_source(
                {
                    "code": spec.code,
                    "host": spec.host,
                    "port": spec.port,
                    "database_name": spec.database,
                    "account": spec.account,
                    "password_kms": sealed,
                    "status": SourceStatus.OK.value,
                    "status_reason": None,
                }
            )
        await self.refresh_sources()
        return source_uuid

    async def sources(self) -> list[DataSource]:
        async with self._sessions() as s:
            return await CatalogRepository(s).sources()

    async def source_spec(self, source_uuid: UUID) -> SourceSpec:
        async with self._sessions() as s:
            row = await CatalogRepository(s).source(source_uuid)
        if row is None:
            raise NotFound("SOURCE_NOT_FOUND", t("source.missing"))
        return await self._spec(row)

    async def _spec(self, row: DataSource) -> SourceSpec:
        try:
            password = (await self._kms.decrypt(row.password_kms)).get_secret_value()
        except KmsError as exc:
            raise SourceError(t("source.passwordFailed", source=row.code), retryable=True) from exc
        return SourceSpec(row.code, row.host, row.port, row.database_name, row.account, password)

    async def refresh_sources(self) -> list[RefreshNote]:
        notes: list[RefreshNote] = []
        # 逐个：各是各的库，一个库同时只读一路
        for row in await self.sources():
            status, reason = SourceStatus.OK, None
            try:
                views = await self.reader.manifest(await self._spec(row))
            except SourceError as exc:
                status = SourceStatus.AUTH_FAILED if exc.auth else SourceStatus.UNREACHABLE
                reason = exc.message
                logger.warning("业务库 %s 读取失败", row.code, exc_info=exc)
                notes.append(RefreshNote(row.code, None, exc.message))
                views = None
            async with self._sessions() as s, s.begin():
                repo = CatalogRepository(s)
                await repo.lock_for_load()
                await repo.mark_source(row.source_uuid, status.value, reason)
                if views is not None:
                    notes += await self._apply(repo, row, views)
                    await repo.relink()
        return notes

    async def _apply(
        self, repo: CatalogRepository, source: DataSource, views: list[ExportManifest]
    ) -> list[RefreshNote]:
        notes = []
        known = await repo.tables([_ods_name(v.view) for v in views])
        owners = {t.code: t.source_uuid for t in await repo.tasks()}
        # 逐个：一个业务库的导出视图，每张各自判断、各自保存
        for view in views:
            code = _ods_name(view.view)
            if owners.get(code, source.source_uuid) != source.source_uuid:
                notes.append(RefreshNote(source.code, view.view, t("source.viewTaken", code=code)))
                continue
            table, change = _ods_table(view, known.get(code))
            if change.describe():
                notes.append(RefreshNote(source.code, view.view, change.describe()))
            if view.unsupported:
                cols = [f"{name} ({kind})" for name, kind in view.unsupported]
                notes.append(
                    RefreshNote(source.code, view.view, t("source.unsupportedTypes", cols=cols))
                )
            table_uuid = await repo.save_table(table)
            await repo.save_task(
                code,
                {
                    "kind": TaskKind.SYNC.value,
                    "table_uuid": table_uuid,
                    "source_uuid": source.source_uuid,
                    "export_view": view.view,
                    "read_mode": view.read_mode.value,
                    "time_column": view.time_column,
                    "reads": [],
                },
            )
        gone = await repo.disable_others(
            TaskKind.SYNC, [_ods_name(v.view) for v in views], source_uuid=source.source_uuid
        )
        return notes + [RefreshNote(source.code, None, t("source.stopped", table=c)) for c in gone]

    async def schema_change(self, task: TaskDef, source: SourceSpec) -> SchemaChange:
        assert task.export_view is not None
        views = {v.view: v for v in await self.reader.manifest(source)}
        view = views.get(task.export_view)
        if view is None:
            raise SourceError(
                t("source.viewGone", source=source.code, export_view=task.export_view),
                retryable=False,
            )
        return ColumnPolicy.judge([c for c in task.table.columns if c != BIZ_DATE], view.columns)

    def problems(self) -> list[str]:
        return [str(v) for i in self._inspectors.values() for v in i.check()]

    async def load_repo(self) -> None:
        problems = self.problems()
        if problems:
            raise CatalogProblem("加工定义校验失败：\n" + "\n".join(problems))
        async with self._sessions() as s, s.begin():
            repo = CatalogRepository(s)
            await repo.lock_for_load()
            topics = await repo.save_topics(self.topics.topics)
            # 逐个：代码仓库里的加工文件，个数固定
            for f in self.topics.files:
                table_uuid = await repo.save_table(_table_of(f))
                await repo.save_task(
                    f.code,
                    {
                        "kind": TaskKind.TRANSFORM.value,
                        "table_uuid": table_uuid,
                        "topic_uuid": topics[f.topic] if f.topic else None,
                        "reads": self._inspectors[f.code].tables(),
                        "sql_hash": f.sql_hash,
                    },
                )
            await repo.disable_others(TaskKind.TRANSFORM, [f.code for f in self.topics.files])
            await repo.relink()
        await self.graph()

    def definition(self, code: str) -> TransformFile:
        return self._inspectors[code].definition

    def render(self, code: str, biz_date: date) -> str:
        return self._inspectors[code].render(
            biz_date, lambda t: Zone.MODELED if t in self._inspectors else Zone.RAW
        )

    async def graph(self) -> TaskGraph:
        async with self._sessions() as s:
            return TaskGraph(await CatalogRepository(s).tasks())

    async def tables(self) -> dict[str, TableInfo]:
        async with self._sessions() as s:
            return await CatalogRepository(s).tables()

    async def topic_rows(self) -> list[Topic]:
        async with self._sessions() as s:
            return await CatalogRepository(s).topics()


def _ods_name(view: str) -> str:
    return f"{Layer.ODS.value}_{view}"


def _table_of(f: TransformFile) -> TableInfo:
    return TableInfo(
        table_uuid=uuid7(),
        code=f.code,
        layer=f.layer,
        title=f.title,
        description=f.description,
        published=f.view is not None,
        span=f.span,
        date_column=f.date_column,
        primary_key=f.primary_key,
        columns=f.columns,
        retention_months=f.retention_months,
        thin_after_days=f.thin_after_days,
        every=f.view.every if f.view else Every.DAY,
    )


def _ods_table(view: ExportManifest, known: TableInfo | None) -> tuple[TableInfo, SchemaChange]:
    old = [c for c in known.columns if c != BIZ_DATE] if known else list(view.columns)
    change = ColumnPolicy.judge(old, view.columns)
    titles = {c.name: c for c in view.columns}
    kept = [
        Column(c.name, c.type, titles[c.name].title, titles[c.name].unit) if c.name in titles else c
        for c in old
    ]
    snapshot = view.read_mode is ReadMode.SNAPSHOT
    return (
        TableInfo(
            table_uuid=known.table_uuid if known else uuid7(),
            code=_ods_name(view.view),
            layer=Layer.ODS,
            title=view.title,
            description=view.description,
            published=False,
            span=Span.DAILY,
            date_column=BIZ_DATE.name,
            primary_key=(BIZ_DATE.name, *view.primary_key) if snapshot else view.primary_key,
            columns=(BIZ_DATE, *kept, *change.added),
            retention_months=None if snapshot else APPEND_RETENTION_MONTHS,
            thin_after_days=SNAPSHOT_THIN_AFTER_DAYS if snapshot else None,
        ),
        change if known else SchemaChange(),
    )
