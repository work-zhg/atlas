"""ProjectRepository：读写项目、项目绑定的模板、角色分配。"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Project, ProjectRole, RoleAssignment, TemplateBinding

__all__ = ["ProjectRepository"]


class ProjectRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, *rows: Project | TemplateBinding | ProjectRole) -> None:
        self._session.add_all(rows)

    # ───────────────────────────── 项目

    async def get(self, project_uuid: UUID) -> Project | None:
        return await self._session.scalar(select(Project).where(Project.uuid == project_uuid))

    async def of_team(self, team_uuid: UUID, *, include_archived: bool) -> list[Project]:
        stmt = select(Project).where(Project.team_uuid == team_uuid).order_by(Project.id)
        if not include_archived:
            stmt = stmt.where(Project.status == "active")
        return list(await self._session.scalars(stmt))

    async def by_name(
        self, team_uuid: UUID, name: str, *, exclude: UUID | None = None
    ) -> UUID | None:
        """团队里叫这个名字的项目；exclude = 不算它自己（改名时）。"""
        stmt = select(Project.uuid).where(Project.team_uuid == team_uuid, Project.name == name)
        if exclude:
            stmt = stmt.where(Project.uuid != exclude)
        return await self._session.scalar(stmt)

    # ───────────────────────────── 绑定的模板

    async def bindings(self, project_uuid: UUID) -> list[TemplateBinding]:
        """按绑定先后。"""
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
        """{模板: 绑了它、还没归档的项目名}。"""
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

    # ───────────────────────────── 角色分配

    async def assignments(
        self, project_uuid: UUID, template_uuids: Collection[UUID]
    ) -> dict[UUID, dict[str, RoleAssignment]]:
        """{模板: 它在这个项目里的角色分配}；没绑定的模板是空的。"""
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

    async def agents_by_template(self, team_uuid: UUID) -> dict[UUID, set[UUID]]:
        """{模板: 在本团队没归档的项目里担任它某个角色的数字员工}（tf_team_agent.uuid）。"""
        rows = await self._session.execute(
            select(TemplateBinding.template_uuid, ProjectRole.assignee_uuid)
            .join(ProjectRole, ProjectRole.binding_uuid == TemplateBinding.uuid)
            .join(Project, Project.uuid == TemplateBinding.project_uuid)
            .where(
                Project.team_uuid == team_uuid,
                Project.status == "active",
                ProjectRole.assignee_type == "agent",
            )
        )
        out: dict[UUID, set[UUID]] = {}
        for tid, agent in rows:
            out.setdefault(tid, set()).add(agent)
        return out

    async def clear_role(self, binding_uuid: UUID, role_key: str) -> None:
        await self._session.execute(
            delete(ProjectRole).where(
                ProjectRole.binding_uuid == binding_uuid, ProjectRole.role_key == role_key
            )
        )
