"""AppWorkspaceRepository：app_workspace 表（c4-model/agent/code-workspace-app.html）。"""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AppWorkspace

__all__ = ["AppWorkspaceRepository"]


class AppWorkspaceRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, space_uuid: UUID) -> AppWorkspace | None:
        return await self._session.scalar(
            select(AppWorkspace).where(AppWorkspace.space_uuid == space_uuid)
        )

    async def status(self, space_uuid: UUID) -> str | None:
        return await self._session.scalar(
            select(AppWorkspace.status).where(AppWorkspace.space_uuid == space_uuid)
        )

    async def unreleased(self, space_uuids: Collection[UUID], app: str) -> list[AppWorkspace]:
        """这几个里，这个应用登记的、还没释放的。"""
        return list(
            await self._session.scalars(
                select(AppWorkspace).where(
                    AppWorkspace.space_uuid.in_(space_uuids),
                    AppWorkspace.app_code == app,
                    AppWorkspace.status != "released",
                )
            )
        )

    async def add(self, space: AppWorkspace) -> bool:
        """→ 登记上了没有；编号已被用（唯一约束）返回 False，调用方的事务不受影响。"""
        try:
            async with self._session.begin_nested():
                self._session.add(space)
                await self._session.flush()
        except IntegrityError:
            return False
        await self._session.refresh(space)
        return True

    async def save(self) -> None:
        await self._session.flush()
