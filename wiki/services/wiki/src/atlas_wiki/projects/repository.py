from __future__ import annotations

from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, and_, false, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Level, ProjectStatus, Visibility, VisibleProjects
from .model import Project

__all__ = ["ProjectRepository", "visible_to"]


def visible_to(visible: VisibleProjects) -> ColumnElement[bool]:
    if visible.type_level >= Level.READ:
        return true()
    return or_(
        Project.visibility == Visibility.PUBLIC, Project.project_uuid.in_(list(visible.levels))
    )


def _owned_by(visible: VisibleProjects) -> ColumnElement[bool]:
    if visible.type_level >= Level.OWNER:
        return true()
    owned = [p for p, level in visible.levels.items() if level >= Level.OWNER]
    return Project.project_uuid.in_(owned)


def _like(word: str) -> str:
    for special in ("\\", "%", "_"):
        word = word.replace(special, f"\\{special}")
    return f"%{word.lower()}%"


class ProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def add(self, project: Project) -> None:
        self.session.add(project)

    async def get(self, project_uuid: UUID) -> Project | None:
        return await self.session.scalar(
            select(Project).where(Project.project_uuid == project_uuid)
        )

    async def many(self, project_uuids: Collection[UUID]) -> dict[UUID, Project]:
        rows = await self.session.scalars(
            select(Project).where(Project.project_uuid.in_(list(project_uuids)))
        )
        return {p.project_uuid: p for p in rows}

    @staticmethod
    def _where(
        visible: VisibleProjects,
        creator: UUID | None,
        *,
        q: str,
        only: Collection[UUID] | None,
        archived: bool,
        mine: bool,
    ) -> list[ColumnElement[bool]]:
        if archived:
            where = [Project.archived_at.is_not(None), _owned_by(visible)]
        else:
            seen = and_(Project.status != ProjectStatus.CREATING, visible_to(visible))
            own = Project.created_by == creator if creator is not None else false()
            where = [Project.archived_at.is_(None), or_(seen, own)]
        if mine:
            granted = Project.project_uuid.in_(list(visible.levels))
            where.append(or_(granted, Project.created_by == creator))
        if only is not None:
            where.append(Project.project_uuid.in_(list(only)))
        for word in q.split():
            like = _like(word)
            where.append(
                or_(
                    func.lower(Project.name).like(like, escape="\\"),
                    func.lower(Project.description).like(like, escape="\\"),
                )
            )
        return where

    async def count(
        self,
        visible: VisibleProjects,
        creator: UUID | None,
        *,
        q: str = "",
        only: Collection[UUID] | None = None,
        archived: bool = False,
        mine: bool = False,
    ) -> int:
        where = self._where(visible, creator, q=q, only=only, archived=archived, mine=mine)
        total = await self.session.scalar(select(func.count()).select_from(Project).where(*where))
        return int(total or 0)

    async def page(
        self,
        visible: VisibleProjects,
        creator: UUID | None,
        *,
        q: str = "",
        only: Collection[UUID] | None = None,
        archived: bool = False,
        mine: bool = False,
        offset: int = 0,
        limit: int = 20,
    ) -> tuple[list[Project], int]:
        where = self._where(visible, creator, q=q, only=only, archived=archived, mine=mine)
        rows = await self.session.scalars(
            select(Project)
            .where(*where)
            .order_by(Project.name, Project.id)
            .offset(offset)
            .limit(limit)
        )
        total = await self.count(visible, creator, q=q, only=only, archived=archived, mine=mine)
        return list(rows), total

    async def stuck(self, before: datetime, limit: int) -> list[tuple[UUID, UUID]]:
        rows = await self.session.execute(
            select(Project.project_uuid, Project.tenant_uuid)
            .where(
                Project.status == ProjectStatus.CREATING,
                Project.error.is_(None),
                Project.updated_at < before,
            )
            .order_by(Project.id)
            .limit(limit)
        )
        return [(r.project_uuid, r.tenant_uuid) for r in rows]

    async def watched(self, after: int, limit: int) -> list[tuple[int, UUID, UUID]]:
        rows = await self.session.execute(
            select(Project.id, Project.project_uuid, Project.tenant_uuid)
            .where(
                Project.id > after,
                Project.status == ProjectStatus.READY,
                Project.archived_at.is_(None),
            )
            .order_by(Project.id)
            .limit(limit)
        )
        return [(r.id, r.project_uuid, r.tenant_uuid) for r in rows]

    async def tenants(self) -> list[UUID]:
        return list(await self.session.scalars(select(Project.tenant_uuid).distinct()))

    async def delete(self, project: Project) -> None:
        await self.session.delete(project)
