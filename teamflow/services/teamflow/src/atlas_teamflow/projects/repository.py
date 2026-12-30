from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from uuid import UUID

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Project, ProjectRole, RoleAssignment, TemplateBinding

__all__ = ["ProjectRepository"]


class ProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, *rows: Project | TemplateBinding | ProjectRole) -> None:
        self._session.add_all(rows)

    async def get(self, project_uuid: UUID) -> Project | None:
        return await self._session.scalar(select(Project).where(Project.uuid == project_uuid))

    async def get_many(self, project_uuids: Collection[UUID]) -> dict[UUID, Project]:
        if not project_uuids:
            return {}
        rows = await self._session.scalars(select(Project).where(Project.uuid.in_(project_uuids)))
        return {row.uuid: row for row in rows}

    async def of_team(self, team_uuid: UUID, *, include_archived: bool) -> list[Project]:
        stmt = select(Project).where(Project.team_uuid == team_uuid).order_by(Project.id)
        if not include_archived:
            stmt = stmt.where(Project.status == "active")
        return list(await self._session.scalars(stmt))

    async def by_name(
        self, team_uuid: UUID, name: str, *, exclude: UUID | None = None
    ) -> UUID | None:
        stmt = select(Project.uuid).where(Project.team_uuid == team_uuid, Project.name == name)
        if exclude:
            stmt = stmt.where(Project.uuid != exclude)
        return await self._session.scalar(stmt)

    async def find(
        self, only: Collection[UUID] | None, words: Collection[str], *, limit: int
    ) -> list[Project]:
        stmt = select(Project).where(Project.status == "active")
        if only is not None:
            stmt = stmt.where(Project.team_uuid.in_(only))
        if words:
            stmt = stmt.where(
                or_(
                    *(
                        column.icontains(word, autoescape=True)
                        for word in words
                        for column in (Project.name, Project.description)
                    )
                )
            )
        return list(await self._session.scalars(stmt.order_by(Project.id).limit(limit)))

    async def named(self, only: Collection[UUID] | None, name: str) -> list[Project]:
        stmt = select(Project).where(Project.name == name).order_by(Project.id)
        if only is not None:
            stmt = stmt.where(Project.team_uuid.in_(only))
        return list(await self._session.scalars(stmt))

    async def templates_used(self, project_uuids: Collection[UUID]) -> dict[UUID, list[UUID]]:
        out: dict[UUID, list[UUID]] = {p: [] for p in project_uuids}
        if out:
            rows = await self._session.execute(
                select(TemplateBinding.project_uuid, TemplateBinding.template_uuid)
                .where(TemplateBinding.project_uuid.in_(project_uuids))
                .order_by(TemplateBinding.id)
            )
            for project, template in rows:
                out[project].append(template)
        return out

    async def active_users_of(self, template_uuid: UUID) -> list[Project]:
        return list(
            await self._session.scalars(
                select(Project)
                .join(TemplateBinding, TemplateBinding.project_uuid == Project.uuid)
                .where(TemplateBinding.template_uuid == template_uuid, Project.status == "active")
                .order_by(Project.name)
            )
        )

    async def assigned_across(
        self, template_uuid: UUID, project_uuids: Collection[UUID]
    ) -> dict[UUID, dict[str, RoleAssignment]]:
        got: dict[UUID, list[ProjectRole]] = {p: [] for p in project_uuids}
        if got:
            rows = await self._session.execute(
                select(TemplateBinding.project_uuid, ProjectRole)
                .join(ProjectRole, ProjectRole.binding_uuid == TemplateBinding.uuid)
                .where(
                    TemplateBinding.template_uuid == template_uuid,
                    TemplateBinding.project_uuid.in_(project_uuids),
                )
                .order_by(ProjectRole.role_key, ProjectRole.sort, ProjectRole.id)
            )
            for project, role in rows:
                got[project].append(role)
        return {project: RoleAssignment.by_role(rs) for project, rs in got.items()}

    async def bindings(self, project_uuid: UUID) -> list[TemplateBinding]:
        return list(
            await self._session.scalars(
                select(TemplateBinding)
                .where(TemplateBinding.project_uuid == project_uuid)
                .order_by(TemplateBinding.id)
            )
        )

    async def binding(self, project_uuid: UUID, template_uuid: UUID) -> TemplateBinding | None:
        return await self._session.scalar(
            select(TemplateBinding).where(
                TemplateBinding.project_uuid == project_uuid,
                TemplateBinding.template_uuid == template_uuid,
            )
        )

    async def remove_binding(self, binding: TemplateBinding) -> None:
        await self._session.delete(binding)

    async def projects_using(self, template_uuids: Collection[UUID]) -> dict[UUID, list[str]]:
        out: dict[UUID, list[str]] = {}
        if not template_uuids:
            return out
        rows = await self._session.execute(
            select(TemplateBinding.template_uuid, Project.name)
            .join(Project, Project.uuid == TemplateBinding.project_uuid)
            .where(TemplateBinding.template_uuid.in_(template_uuids), Project.status == "active")
            .order_by(Project.name)
        )
        for tid, name in rows:
            out.setdefault(tid, []).append(name)
        return out

    async def assignments(
        self, project_uuid: UUID, template_uuids: Collection[UUID]
    ) -> dict[UUID, dict[str, RoleAssignment]]:
        got: dict[UUID, list[ProjectRole]] = {t: [] for t in template_uuids}
        if got:
            rows = await self._session.execute(
                select(TemplateBinding.template_uuid, ProjectRole)
                .join(ProjectRole, ProjectRole.binding_uuid == TemplateBinding.uuid)
                .where(
                    TemplateBinding.project_uuid == project_uuid,
                    TemplateBinding.template_uuid.in_(template_uuids),
                )
                .order_by(ProjectRole.role_key, ProjectRole.sort, ProjectRole.id)
            )
            for tid, role in rows:
                got[tid].append(role)
        return {tid: RoleAssignment.by_role(rs) for tid, rs in got.items()}

    async def roles_given(self, template_uuid: UUID) -> set[str]:
        return set(
            await self._session.scalars(
                select(ProjectRole.role_key)
                .join(TemplateBinding, TemplateBinding.uuid == ProjectRole.binding_uuid)
                .where(TemplateBinding.template_uuid == template_uuid)
                .distinct()
            )
        )

    async def clear_roles(self, binding_uuid: UUID, replaced: Mapping[str, Sequence[str]]) -> None:
        by_kind: dict[str, list[str]] = {}
        for role_key, kinds in replaced.items():
            for kind in kinds:
                by_kind.setdefault(kind, []).append(role_key)
        if not by_kind:
            return
        await self._session.execute(
            delete(ProjectRole).where(
                ProjectRole.binding_uuid == binding_uuid,
                or_(
                    *(
                        and_(ProjectRole.assignee_type == kind, ProjectRole.role_key.in_(roles))
                        for kind, roles in by_kind.items()
                    )
                ),
            )
        )
