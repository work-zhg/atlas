from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import FlowTemplate, TemplateDraft, TemplateVersion

__all__ = ["TemplateRepository"]


class TemplateRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, row: FlowTemplate | TemplateDraft | TemplateVersion) -> None:
        self._session.add(row)

    async def get(self, template_uuid: UUID) -> FlowTemplate | None:
        return await self._session.scalar(
            select(FlowTemplate).where(FlowTemplate.uuid == template_uuid)
        )

    async def get_many(self, template_uuids: Collection[UUID]) -> dict[UUID, FlowTemplate]:
        if not template_uuids:
            return {}
        rows = await self._session.scalars(
            select(FlowTemplate).where(FlowTemplate.uuid.in_(template_uuids))
        )
        return {t.uuid: t for t in rows}

    async def by_name(self, name: str, *, exclude: UUID | None = None) -> UUID | None:
        stmt = select(FlowTemplate.uuid).where(FlowTemplate.name == name)
        if exclude:
            stmt = stmt.where(FlowTemplate.uuid != exclude)
        return await self._session.scalar(stmt)

    async def of_team(self, team_uuid: UUID, *, include_archived: bool) -> list[FlowTemplate]:
        stmt = (
            select(FlowTemplate)
            .where(FlowTemplate.team_uuid == team_uuid)
            .order_by(FlowTemplate.id)
        )
        if not include_archived:
            stmt = stmt.where(FlowTemplate.status == "active")
        return list(await self._session.scalars(stmt))

    async def locked(self, template_uuid: UUID) -> FlowTemplate | None:
        return await self._session.scalar(
            select(FlowTemplate)
            .where(FlowTemplate.uuid == template_uuid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def locked_draft(self, template_uuid: UUID) -> TemplateDraft | None:
        return await self._session.scalar(
            select(TemplateDraft)
            .where(TemplateDraft.template_uuid == template_uuid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    async def from_thread(self, team_uuid: UUID, thread: str) -> list[FlowTemplate]:
        return list(
            await self._session.scalars(
                select(FlowTemplate)
                .where(FlowTemplate.team_uuid == team_uuid, FlowTemplate.source_thread == thread)
                .order_by(FlowTemplate.id)
            )
        )

    async def find(
        self, only: Collection[UUID] | None, words: Collection[str], *, limit: int
    ) -> list[FlowTemplate]:
        stmt = select(FlowTemplate).where(FlowTemplate.status == "active")
        if only is not None:
            stmt = stmt.where(FlowTemplate.team_uuid.in_(only))
        if words:
            stmt = stmt.where(
                or_(
                    *(
                        column.icontains(word, autoescape=True)
                        for word in words
                        for column in (FlowTemplate.name, FlowTemplate.description)
                    )
                )
            )
        return list(await self._session.scalars(stmt.order_by(FlowTemplate.id).limit(limit)))

    async def named(self, name: str) -> FlowTemplate | None:
        return await self._session.scalar(select(FlowTemplate).where(FlowTemplate.name == name))

    async def drafts(self, template_uuids: Collection[UUID]) -> dict[UUID, TemplateDraft]:
        if not template_uuids:
            return {}
        rows = await self._session.scalars(
            select(TemplateDraft).where(TemplateDraft.template_uuid.in_(template_uuids))
        )
        return {d.template_uuid: d for d in rows}

    async def latest_published(
        self, template_uuids: Collection[UUID]
    ) -> dict[UUID, TemplateVersion]:
        if not template_uuids:
            return {}
        rows = await self._session.scalars(
            select(TemplateVersion)
            .join(FlowTemplate, FlowTemplate.uuid == TemplateVersion.template_uuid)
            .where(
                FlowTemplate.uuid.in_(template_uuids),
                TemplateVersion.version_no == FlowTemplate.latest_version_no,
            )
        )
        return {v.template_uuid: v for v in rows}

    async def versions_by_uuid(
        self, version_uuids: Collection[UUID]
    ) -> dict[UUID, TemplateVersion]:
        if not version_uuids:
            return {}
        rows = await self._session.scalars(
            select(TemplateVersion).where(TemplateVersion.uuid.in_(version_uuids))
        )
        return {v.uuid: v for v in rows}

    async def versions(self, template_uuid: UUID) -> list[TemplateVersion]:
        return list(
            await self._session.scalars(
                select(TemplateVersion)
                .where(TemplateVersion.template_uuid == template_uuid)
                .order_by(TemplateVersion.version_no.desc())
            )
        )
