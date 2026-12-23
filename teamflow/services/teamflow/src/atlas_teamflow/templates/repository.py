"""TemplateRepository：读写流程模板的三张表（模板、草稿、发布版）。

★ 都能一次取一批（…_many、drafts、versions_by_uuid）：列表里不逐个查。
"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import FlowTemplate, TemplateDraft, TemplateVersion

__all__ = ["TemplateRepository"]


class TemplateRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, row: FlowTemplate | TemplateDraft | TemplateVersion) -> None:
        self._session.add(row)

    # ───────────────────────────── 模板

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
        """租户内叫这个名字的模板；exclude = 不算它自己（改名时）。"""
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

    async def lock(self, template_uuid: UUID) -> None:
        """锁模板行：两个人同时发布时版本号不撞。"""
        await self._session.execute(
            select(FlowTemplate.id).where(FlowTemplate.uuid == template_uuid).with_for_update()
        )

    # ───────────────────────────── 草稿、发布版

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
        """{模板: 最新发布版}；没发布过的不在里面。"""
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
        """从新到旧。"""
        return list(
            await self._session.scalars(
                select(TemplateVersion)
                .where(TemplateVersion.template_uuid == template_uuid)
                .order_by(TemplateVersion.version_no.desc())
            )
        )
