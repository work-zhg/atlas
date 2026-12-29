from __future__ import annotations

from uuid import UUID

from atlas_servicekit import Sessions

from ..repo import RepoHost
from .repository import ProjectRepository

__all__ = ["PushRules"]


class PushRules:
    def __init__(self, sessions: Sessions, host: RepoHost) -> None:
        self._sessions = sessions
        self._host = host

    async def refresh(self, project_uuid: UUID) -> None:
        rule = await self._host.push_rule(project_uuid)
        async with self._sessions() as session:
            project = await ProjectRepository(session).get(project_uuid)
            if project is not None:
                project.push_rule = rule
            await session.commit()
