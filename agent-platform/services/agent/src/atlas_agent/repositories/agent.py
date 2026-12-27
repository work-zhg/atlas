from __future__ import annotations

import builtins
from collections.abc import Collection
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, defer

from ..db.models import Agent, AgentVersion, AppUser, Thread


class AgentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_many(self, agent_ids: Collection[UUID]) -> dict[UUID, tuple[Agent, AgentVersion]]:
        if not agent_ids:
            return {}
        cv = aliased(AgentVersion)
        stmt = (
            select(Agent, cv)
            .join(cv, cv.agent_version_uuid == Agent.current_version_uuid)
            .where(Agent.agent_uuid.in_(agent_ids))
        )
        return {a.agent_uuid: (a, v) for a, v in (await self._session.execute(stmt)).all()}

    async def get(self, agent_id: UUID) -> tuple[Agent, AgentVersion] | None:
        return (await self.get_many([agent_id])).get(agent_id)

    async def version(self, version_id: UUID) -> AgentVersion | None:
        stmt = select(AgentVersion).where(AgentVersion.agent_version_uuid == version_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_slug(self, slug: str) -> Agent | None:
        stmt = select(Agent).where(Agent.slug == slug)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list(
        self,
        *,
        q: str | None = None,
        status: str | None = None,
        model: str | None = None,
        limit: int = 50,
        visible: Any = None,
        created_by: UUID | None = None,
        not_created_by: UUID | None = None,
        cursor: tuple[datetime, UUID] | None = None,
    ) -> builtins.list[tuple[Agent, AgentVersion]]:
        cv = aliased(AgentVersion)
        stmt = select(Agent, cv).join(cv, cv.agent_version_uuid == Agent.current_version_uuid)
        if visible is not None:
            stmt = stmt.where(visible)
        if created_by is not None:
            stmt = stmt.where(Agent.created_by_uuid == created_by)
        if not_created_by is not None:
            stmt = stmt.where(Agent.created_by_uuid != not_created_by)

        if status:
            stmt = stmt.where(Agent.status == status)
        if q:
            pattern = f"%{q}%"
            stmt = stmt.where(
                or_(
                    Agent.name.ilike(pattern),
                    Agent.slug.ilike(pattern),
                    Agent.description.ilike(pattern),
                )
            )
        if model:
            stmt = stmt.where(cv.spec["model"]["model"].as_string() == model)

        if cursor is not None:
            ts, last_id = cursor
            stmt = stmt.where(
                or_(
                    Agent.updated_at < ts,
                    and_(Agent.updated_at == ts, Agent.agent_uuid < last_id),
                )
            )
        stmt = stmt.order_by(Agent.updated_at.desc(), Agent.agent_uuid.desc()).limit(limit)
        return [(r[0], r[1]) for r in (await self._session.execute(stmt)).all()]

    async def list_versions(
        self, agent_id: UUID, *, limit: int, before: int | None = None
    ) -> builtins.list[AgentVersion]:
        stmt = (
            select(AgentVersion)
            .options(defer(AgentVersion.spec, raiseload=True))
            .where(AgentVersion.agent_uuid == agent_id, AgentVersion.kind == "release")
            .order_by(AgentVersion.version.desc())
            .limit(limit)
        )
        if before is not None:
            stmt = stmt.where(AgentVersion.version < before)
        return list((await self._session.execute(stmt)).scalars())

    async def release(self, agent_id: UUID, version: int) -> AgentVersion | None:
        stmt = select(AgentVersion).where(
            AgentVersion.agent_uuid == agent_id,
            AgentVersion.version == version,
            AgentVersion.kind == "release",
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def owner_names(self, user_ids: builtins.list[UUID]) -> dict[UUID, str]:
        if not user_ids:
            return {}
        rows = await self._session.execute(
            select(AppUser.user_uuid, AppUser.name).where(AppUser.user_uuid.in_(set(user_ids)))
        )
        return {r[0]: r[1] for r in rows.all()}

    async def last_used(
        self, agent_ids: builtins.list[UUID], *, user_id: UUID
    ) -> dict[UUID, datetime]:
        if not agent_ids:
            return {}
        rows = await self._session.execute(
            select(Thread.agent_uuid, func.max(Thread.updated_at))
            .where(
                Thread.agent_uuid.in_(agent_ids),
                Thread.created_by_uuid == user_id,
                Thread.parent_thread_uuid.is_(None),
                Thread.status != "preview",
            )
            .group_by(Thread.agent_uuid)
        )
        return {r[0]: r[1] for r in rows.all()}

    async def create(
        self,
        *,
        slug: str,
        name: str,
        description: str,
        avatar_key: str,
        spec: dict[str, Any],
        created_by: UUID,
        auth_subject: str = "user",
    ) -> tuple[Agent, AgentVersion]:
        agent = Agent(
            slug=slug,
            name=name,
            description=description,
            avatar_key=avatar_key,
            status="draft",
            created_by_uuid=created_by,
            auth_subject=auth_subject,
        )
        self._session.add(agent)
        await self._session.flush()

        version = AgentVersion(
            agent_uuid=agent.agent_uuid, version=1, spec=spec, created_by_uuid=created_by
        )
        self._session.add(version)
        await self._session.flush()

        agent.current_version_uuid = version.agent_version_uuid
        await self._session.flush()
        await self._session.refresh(agent)
        await self._session.refresh(version)
        return agent, version

    async def add_version(
        self, *, agent: Agent, spec: dict[str, Any], created_by: UUID, note: str = ""
    ) -> AgentVersion:
        next_version = await self._next_version(agent.agent_uuid)
        version = AgentVersion(
            agent_uuid=agent.agent_uuid,
            version=next_version,
            spec=spec,
            created_by_uuid=created_by,
            note=note,
        )
        self._session.add(version)
        await self._session.flush()

        agent.current_version_uuid = version.agent_version_uuid
        agent.updated_at = func.now()
        agent.draft_rev += 1
        agent.draft_updated_by_uuid = created_by
        await self._session.flush()
        await self._session.refresh(agent)
        await self._session.refresh(version)
        return version

    async def rewrite_version(
        self, *, agent: Agent, spec: dict[str, Any], created_by: UUID, note: str = ""
    ) -> AgentVersion:
        version = (
            await self._session.execute(
                select(AgentVersion).where(
                    AgentVersion.agent_version_uuid == agent.current_version_uuid
                )
            )
        ).scalar_one()
        version.spec = spec
        version.note = note
        version.created_by_uuid = created_by
        agent.updated_at = func.now()
        agent.draft_rev += 1
        agent.draft_updated_by_uuid = created_by
        await self._session.flush()
        await self._session.refresh(agent)
        await self._session.refresh(version)
        return version

    async def save_draft(
        self, agent: Agent, spec: dict[str, Any] | None, *, by: UUID | None = None
    ) -> None:
        agent.draft_spec = spec
        agent.draft_updated_at = datetime.now(UTC) if spec is not None else None
        agent.draft_updated_by_uuid = by
        agent.draft_rev += 1
        await self._session.flush()

    async def lock(self, agent: Agent) -> None:
        await self._session.refresh(agent, with_for_update=True)

    async def preview_version(
        self, *, agent: Agent, spec: dict[str, Any], created_by: UUID
    ) -> AgentVersion:
        last = (
            await self._session.execute(
                select(AgentVersion)
                .where(AgentVersion.agent_uuid == agent.agent_uuid, AgentVersion.kind == "preview")
                .order_by(AgentVersion.version.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if last is not None and last.spec == spec:
            return last
        lowest = (
            await self._session.execute(
                select(func.coalesce(func.min(AgentVersion.version), 0)).where(
                    AgentVersion.agent_uuid == agent.agent_uuid
                )
            )
        ).scalar_one()
        version = AgentVersion(
            agent_uuid=agent.agent_uuid,
            version=min(int(lowest), 0) - 1,
            spec=spec,
            created_by_uuid=created_by,
            kind="preview",
        )
        self._session.add(version)
        await self._session.flush()
        await self._session.refresh(version)
        return version

    async def _next_version(self, agent_id: UUID) -> int:
        stmt = select(func.coalesce(func.max(AgentVersion.version), 0)).where(
            AgentVersion.agent_uuid == agent_id
        )
        return int((await self._session.execute(stmt)).scalar_one()) + 1

    async def soft_delete(self, agent: Agent) -> None:
        agent.status = "archived"
        agent.updated_at = func.now()
        await self._session.flush()
        await self._session.refresh(agent)
