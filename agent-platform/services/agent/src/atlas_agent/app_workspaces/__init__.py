from __future__ import annotations

import asyncio
from collections.abc import Collection
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Agent, AppWorkspace
from ..domain.workspace_layout import app_space_prefix
from ..errors import Conflict, NotFound
from ..i18n import t
from ..providers.filesystem import UserFiles, make_space_files
from .repository import AppWorkspaceRepository

__all__ = ["AppWorkspaces", "AttachPolicy", "SpaceReleased"]


class SpaceReleased(Conflict):
    status_code = 410
    code = "SPACE_RELEASED"


class AttachPolicy:
    @staticmethod
    def check(space: AppWorkspace, *, app: str | None, agent: Agent) -> None:
        if space.app_code != app:
            raise NotFound(t("appWorkspace.missing"), app_workspace=str(space.space_uuid))
        if space.released:
            raise SpaceReleased(t("appWorkspace.released"), app_workspace=str(space.space_uuid))
        if not agent.acts_as_itself:
            raise Conflict(
                t("appWorkspace.digitalOnly"),
                app_workspace=str(space.space_uuid),
                agent_id=str(agent.agent_uuid),
            )


class AppWorkspaces:
    def __init__(self, session: AsyncSession, settings: Any) -> None:
        self._repo = AppWorkspaceRepository(session)
        self._settings = settings

    async def get(self, space_uuid: UUID, *, app: str | None) -> AppWorkspace:
        space = await self._repo.get(space_uuid)
        if space is None or app is None or space.app_code != app:
            raise NotFound(t("appWorkspace.missing"), app_workspace=str(space_uuid))
        return space

    async def open(
        self, space_uuid: UUID, title: str, *, app: str | None, actor: UUID
    ) -> tuple[AppWorkspace, bool]:
        if app is None:
            raise Conflict(t("appWorkspace.appsOnly"))
        existing = await self._repo.get(space_uuid)
        if existing is not None:
            if existing.app_code != app:
                raise Conflict(t("appWorkspace.idTakenByOther"), app_workspace=str(space_uuid))
            if existing.released:
                raise SpaceReleased(t("appWorkspace.released"), app_workspace=str(space_uuid))
            return existing, False
        space = AppWorkspace(
            space_uuid=space_uuid,
            app_code=app,
            title=title,
            prefix=f"{app_space_prefix(app, space_uuid)}/",
            created_by_uuid=actor,
        )
        if not await self._repo.add(space):
            raced = await self._repo.get(space_uuid)
            if raced is not None and raced.app_code == app and not raced.released:
                return raced, False
            raise Conflict(t("appWorkspace.idTaken"), app_workspace=str(space_uuid))
        return space, True

    async def release(self, space_uuids: Collection[UUID], *, app: str | None) -> None:
        if app is None or not space_uuids:
            return
        spaces = await self._repo.unreleased(space_uuids, app)
        areas = [make_space_files(self._settings, s.prefix.rstrip("/")) for s in spaces]

        def clear() -> None:
            for files in areas:
                if files is not None:
                    files.clear()

        await asyncio.to_thread(clear)
        for space in spaces:
            space.status = "released"
            space.released_at = datetime.now(UTC)
        await self._repo.save()

    async def attach(self, space_uuid: UUID, *, app: str | None, agent: Agent) -> AppWorkspace:
        space = await self.get(space_uuid, app=app)
        AttachPolicy.check(space, app=app, agent=agent)
        return space

    async def files(self, space_uuid: UUID, *, app: str | None) -> UserFiles:
        space = await self.get(space_uuid, app=app)
        if space.released:
            raise SpaceReleased(t("appWorkspace.released"), app_workspace=str(space_uuid))
        files = make_space_files(self._settings, space.prefix.rstrip("/"))
        if files is None:
            raise NotFound(t("workspace.noStorage"))
        return files

    async def released(self, space_uuid: UUID) -> bool:
        return await self._repo.status(space_uuid) != "active"
