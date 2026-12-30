from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import ColumnElement, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Caller, Visibility
from ..naming import PRESETS
from .model import Dataset, DatasetField, Metric

__all__ = ["DatasetFilter", "DatasetRepository", "DatasetUsage"]


@dataclass(frozen=True)
class DatasetFilter:
    conn_uuid: UUID | None = None
    visibility: Visibility | None = None
    q: str = ""
    readable_by: Caller | None = None
    words: tuple[str, ...] = ()

    def where(self) -> list[ColumnElement[bool]]:
        out: list[ColumnElement[bool]] = []
        if self.conn_uuid is not None:
            out.append(Dataset.conn_uuid == self.conn_uuid)
        if self.visibility is not None:
            out.append(Dataset.visibility == self.visibility.value)
        if needle := self.q.strip():
            out.append(
                or_(
                    Dataset.name.icontains(needle, autoescape=True),
                    Dataset.description.icontains(needle, autoescape=True),
                    Dataset.table_name.icontains(needle, autoescape=True),
                    Dataset.preset.is_not(None) & Dataset.name.in_(PRESETS.like(needle)),
                )
            )
        out += [_mentions(word) for word in self.words]
        if self.readable_by is not None and not self.readable_by.snapshot.all_datasets:
            out.append(
                or_(
                    Dataset.visibility == Visibility.PUBLIC.value,
                    Dataset.dataset_uuid.in_(self.readable_by.snapshot.datasets),
                )
            )
        return out


def _mentions(word: str) -> ColumnElement[bool]:
    preset = PRESETS.like(word)
    metrics = (
        select(Metric.id)
        .where(
            Metric.dataset_uuid == Dataset.dataset_uuid,
            or_(Metric.name.icontains(word, autoescape=True), Metric.name.in_(preset)),
        )
        .exists()
    )
    fields = (
        select(DatasetField.id)
        .where(
            DatasetField.dataset_uuid == Dataset.dataset_uuid,
            DatasetField.label.icontains(word, autoescape=True),
        )
        .exists()
    )
    return or_(
        Dataset.name.icontains(word, autoescape=True),
        Dataset.description.icontains(word, autoescape=True),
        Dataset.preset.is_not(None) & Dataset.name.in_(preset),
        metrics,
        fields,
    )


class DatasetRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, dataset_uuid: UUID) -> Dataset | None:
        return await self.session.scalar(
            select(Dataset).where(Dataset.dataset_uuid == dataset_uuid)
        )

    async def many(self, uuids: list[UUID]) -> list[Dataset]:
        if not uuids:
            return []
        return list(
            await self.session.scalars(select(Dataset).where(Dataset.dataset_uuid.in_(uuids)))
        )

    async def page(
        self, flt: DatasetFilter, *, newest: bool, offset: int, limit: int
    ) -> tuple[list[Dataset], int]:
        where = flt.where()
        order = (
            (Dataset.updated_at.desc(), Dataset.id.desc()) if newest else (Dataset.name, Dataset.id)
        )
        rows = await self.session.scalars(
            select(Dataset).where(*where).order_by(*order).offset(offset).limit(limit)
        )
        total = await self.session.scalar(select(func.count()).select_from(Dataset).where(*where))
        return list(rows), int(total or 0)

    async def per_connection(self) -> dict[UUID, int]:
        rows = await self.session.execute(
            select(Dataset.conn_uuid, func.count()).group_by(Dataset.conn_uuid)
        )
        return {conn_uuid: n for conn_uuid, n in rows}

    async def by_name(self, name: str) -> Dataset | None:
        return await self.session.scalar(select(Dataset).where(Dataset.name == name))

    def add(self, ds: Dataset) -> None:
        self.session.add(ds)

    async def save(self) -> None:
        await self.session.flush()

    async def delete(self, ds: Dataset) -> None:
        await self.session.delete(ds)
        await self.session.flush()

    async def record_schema(self, dataset_uuid: UUID, missing: list[str], added: list[str]) -> None:
        await self.session.execute(
            update(Dataset)
            .where(Dataset.dataset_uuid == dataset_uuid)
            .values(schema_missing=missing, schema_added=added, schema_checked_at=utcnow())
            .execution_options(synchronize_session=False)
        )

    async def count_on(self, conn_uuid: UUID) -> int:
        return int(
            await self.session.scalar(
                select(func.count()).select_from(Dataset).where(Dataset.conn_uuid == conn_uuid)
            )
            or 0
        )


class DatasetUsage:
    async def datasets_on(self, session: AsyncSession, conn_uuid: UUID) -> int:
        return await DatasetRepository(session).count_on(conn_uuid)
