from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.builtin import super_role_uuid
from ..common import advisory_lock
from ..db.models import User
from ..errors import Conflict, Forbidden
from ..i18n import t
from ..kernel.audit import Actor
from ..states import Status
from .effective import EffectivePermissions

__all__ = ["SuperAdminGuard"]


class SuperAdminGuard:
    def __init__(self, session: AsyncSession, actor: Actor) -> None:
        self.session = session
        self.actor = actor

    @asynccontextmanager
    async def protect(self) -> AsyncIterator[None]:
        await advisory_lock(self.session, "uc_super_guard")
        before = await self._active()
        yield
        await self.session.flush()
        after = await self._active()
        if before is None or after is None:
            return
        if before != after and not self._is_one_of(before):
            raise Forbidden("SUPER_ADMIN_ONLY", t("superAdmin.onlyBySuper"))
        if not after:
            raise Conflict("LAST_SUPER_ADMIN", t("superAdmin.mustKeepOne"))

    async def check_account(self, user_uuid: UUID) -> None:
        admins = await self._active()
        if admins and user_uuid in admins and not self._is_one_of(admins):
            raise Forbidden("SUPER_ADMIN_ONLY", t("superAdmin.protected"))

    def _is_one_of(self, admins: set[UUID]) -> bool:
        by = self.actor.user_uuid
        return by is None or by in admins

    async def _active(self) -> set[UUID] | None:
        role_uuid = await super_role_uuid(self.session)
        if role_uuid is None:
            return None
        holders = (await EffectivePermissions(self.session).holders([role_uuid]))[role_uuid]
        if not holders:
            return set()
        return set(
            await self.session.scalars(
                select(User.uuid).where(User.uuid.in_(list(holders)), User.status == Status.ACTIVE)
            )
        )
