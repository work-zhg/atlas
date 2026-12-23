"""超级管理员保护（权限设计 §09）：企业至少要有一名在职的。实现人员与组织的 AccessGuard。

★ 改完之后再检查：能减少超级管理员的路径很多（停用、调部门、移动部门、撤授权、改岗位……），
  逐条预判容易漏。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.builtin import super_role_uuid
from ..common import advisory_lock
from ..db.models import User
from ..errors import Conflict
from ..states import Status
from .effective import EffectivePermissions

__all__ = ["SuperAdminGuard"]


class SuperAdminGuard:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    @asynccontextmanager
    async def protect(self) -> AsyncIterator[None]:
        """可能减少超级管理员的写操作包在这里：先串行化，变更后校验，失败抛错由请求事务整体回滚。

        ★ 串行化避免「两个管理员同时撤销两位超级管理员，各自检查都通过」（权限设计 §09）。
        """
        await advisory_lock(self.session, "uc_super_guard")
        yield
        await self.session.flush()
        await self._assert_exists()

    async def _assert_exists(self) -> None:
        role_uuid = await super_role_uuid(self.session)
        if role_uuid is None:  # 内置角色尚未同步（只在测试的空库里出现）
            return
        holders = (await EffectivePermissions(self.session).holders([role_uuid]))[role_uuid]
        if holders:
            active = await self.session.scalar(
                select(User.uuid)
                .where(User.uuid.in_(list(holders)), User.status == Status.ACTIVE)
                .limit(1)
            )
            if active is not None:
                return
        raise Conflict("LAST_SUPER_ADMIN", "该操作会导致没有可用的超级管理员")
