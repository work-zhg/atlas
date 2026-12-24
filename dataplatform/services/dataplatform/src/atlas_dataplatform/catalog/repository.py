"""CatalogRepository：读写目录的表（dp_source、dp_topic、dp_table、dp_table_column、dp_task、
dp_task_upstream）。"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any
from uuid import UUID

from atlas_base import utcnow, uuid7
from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..warehouse import Span
from .definitions import TopicDef
from .graph import TaskDef
from .model import (
    Column,
    DataSource,
    Layer,
    ReadMode,
    TableColumn,
    TableInfo,
    Task,
    TaskKind,
    TaskUpstream,
    Topic,
    WarehouseTable,
)

__all__ = ["CatalogRepository"]

#: 装载定义、刷新清单在全集群同一时刻只有一个在做
_LOAD_LOCK = 0x64705F636174  # "dp_cat"


class CatalogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def lock_for_load(self) -> None:
        """到事务结束为止。"""
        await self.session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOAD_LOCK})

    # ── 业务库

    async def sources(self) -> list[DataSource]:
        return list(await self.session.scalars(select(DataSource).order_by(DataSource.id)))

    async def source(self, source_uuid: UUID) -> DataSource | None:
        return await self.session.scalar(
            select(DataSource).where(DataSource.source_uuid == source_uuid)
        )

    async def save_source(self, values: dict[str, Any]) -> UUID:
        now = utcnow()
        stmt = insert(DataSource).values(
            source_uuid=uuid7(), created_at=now, updated_at=now, **values
        )
        upsert = stmt.on_conflict_do_update(
            index_elements=[DataSource.code],
            set_={k: v for k, v in values.items() if k != "code"} | {"updated_at": now},
        ).returning(DataSource.source_uuid)
        return (await self.session.execute(upsert)).scalar_one()

    async def mark_source(self, source_uuid: UUID, status: str, reason: str | None) -> None:
        await self.session.execute(
            update(DataSource)
            .where(DataSource.source_uuid == source_uuid)
            .values(status=status, status_reason=reason, checked_at=utcnow())
        )

    # ── 主题

    async def save_topics(self, topics: Sequence[TopicDef]) -> dict[str, UUID]:
        if topics:
            now = utcnow()
            stmt = insert(Topic).values(
                [
                    {
                        "topic_uuid": uuid7(),
                        "code": t.code,
                        "title": t.title,
                        "deadline": t.deadline,
                        "created_at": now,
                        "updated_at": now,
                    }
                    for t in topics
                ]
            )
            await self.session.execute(
                stmt.on_conflict_do_update(
                    index_elements=[Topic.code],
                    set_={
                        "title": stmt.excluded.title,
                        "deadline": stmt.excluded.deadline,
                        "updated_at": now,
                    },
                )
            )
        rows = await self.session.execute(select(Topic.code, Topic.topic_uuid))
        return {code: topic_uuid for code, topic_uuid in rows}

    async def topics(self) -> list[Topic]:
        return list(await self.session.scalars(select(Topic).order_by(Topic.id)))

    # ── 表和任务

    async def tables(self, codes: Iterable[str] | None = None) -> dict[str, TableInfo]:
        stmt = select(WarehouseTable)
        if codes is not None:
            stmt = stmt.where(WarehouseTable.code.in_(list(codes)))
        tables = list(await self.session.scalars(stmt.order_by(WarehouseTable.code)))
        cols = await self.session.scalars(
            select(TableColumn)
            .where(TableColumn.table_uuid.in_([t.table_uuid for t in tables]))
            .order_by(TableColumn.table_uuid, TableColumn.position)
        )
        by_table: dict[UUID, list[Column]] = {}
        for c in cols:
            by_table.setdefault(c.table_uuid, []).append(Column(c.name, c.type, c.title, c.unit))
        return {
            t.code: TableInfo(
                table_uuid=t.table_uuid,
                code=t.code,
                layer=Layer(t.layer),
                title=t.title,
                description=t.description,
                published=t.published,
                span=Span(t.span),
                date_column=t.date_column,
                primary_key=tuple(t.primary_key),
                columns=tuple(by_table.get(t.table_uuid, ())),
                retention_months=t.retention_months,
                thin_after_days=t.thin_after_days,
            )
            for t in tables
        }

    async def save_table(self, table: TableInfo) -> UUID:
        """按表名覆盖：列整个换成给的这一组。返回表的编号（新表用给的，已有的不变）。"""
        now = utcnow()
        values = {
            "layer": table.layer.value,
            "title": table.title,
            "description": table.description,
            "published": table.published,
            "span": table.span.value,
            "date_column": table.date_column,
            "primary_key": list(table.primary_key),
            "retention_months": table.retention_months,
            "thin_after_days": table.thin_after_days,
            "updated_at": now,
        }
        stmt = (
            insert(WarehouseTable)
            .values(table_uuid=table.table_uuid, code=table.code, created_at=now, **values)
            .on_conflict_do_update(index_elements=[WarehouseTable.code], set_=values)
            .returning(WarehouseTable.table_uuid)
        )
        table_uuid = (await self.session.execute(stmt)).scalar_one()
        await self.session.execute(delete(TableColumn).where(TableColumn.table_uuid == table_uuid))
        await self.session.execute(
            insert(TableColumn),
            [
                {
                    "table_uuid": table_uuid,
                    "name": c.name,
                    "type": c.type,
                    "title": c.title,
                    "unit": c.unit,
                    "position": i,
                    "created_at": now,
                    "updated_at": now,
                }
                for i, c in enumerate(table.columns)
            ],
        )
        return table_uuid

    async def save_task(self, code: str, values: dict[str, Any]) -> None:
        now = utcnow()
        values = {"enabled": True, "updated_at": now, **values}
        await self.session.execute(
            insert(Task)
            .values(task_uuid=uuid7(), code=code, created_at=now, **values)
            .on_conflict_do_update(index_elements=[Task.code], set_=values)
        )

    async def disable_others(
        self, kind: TaskKind, keep: Iterable[str], *, source_uuid: UUID | None = None
    ) -> list[str]:
        """清单或仓库里撤掉的任务停用，返回这次停用的。"""
        stmt = (
            update(Task)
            .where(Task.kind == kind.value, Task.enabled, Task.code.notin_(list(keep)))
            .values(enabled=False)
        )
        if source_uuid is not None:
            stmt = stmt.where(Task.source_uuid == source_uuid)
        return list(await self.session.scalars(stmt.returning(Task.code)))

    async def relink(self) -> None:
        """按 SQL 里用到的表名重算上下游。"""
        tasks = list(await self.session.scalars(select(Task).where(Task.enabled)))
        by_code = {t.code: t.task_uuid for t in tasks}
        now = utcnow()
        edges = [
            {
                "task_uuid": t.task_uuid,
                "upstream_task_uuid": by_code[name],
                "created_at": now,
                "updated_at": now,
            }
            for t in tasks
            for name in t.reads
            if name in by_code
        ]
        await self.session.execute(delete(TaskUpstream))
        if edges:
            await self.session.execute(insert(TaskUpstream), edges)

    async def tasks(self) -> list[TaskDef]:
        rows = list(await self.session.scalars(select(Task).where(Task.enabled)))
        tables = {t.table_uuid: t for t in (await self.tables()).values()}
        ups: dict[UUID, set[UUID]] = {}
        for e in await self.session.scalars(select(TaskUpstream)):
            ups.setdefault(e.task_uuid, set()).add(e.upstream_task_uuid)
        codes = {t.code for t in rows}
        return [
            TaskDef(
                task_uuid=t.task_uuid,
                code=t.code,
                kind=TaskKind(t.kind),
                table=tables[t.table_uuid],
                topic_uuid=t.topic_uuid,
                source_uuid=t.source_uuid,
                export_view=t.export_view,
                read_mode=ReadMode(t.read_mode) if t.read_mode else None,
                time_column=t.time_column,
                upstreams=frozenset(ups.get(t.task_uuid, ())),
                absent=tuple(sorted(set(t.reads) - codes)),
            )
            for t in rows
        ]
