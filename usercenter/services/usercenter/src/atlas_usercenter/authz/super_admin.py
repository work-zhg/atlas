"""超级管理员保护（权限设计 §09）。实现人员与组织的 AccessGuard。

· 企业至少要有一名在职的超级管理员
· 动超级管理员的，自己也得是超级管理员：「用户管理员」能授权、能重置密码，不挡的话他把这个角色
  授给自己、或者重置超级管理员的密码再登录，就什么都能做了

★ 改完之后再检查：能增减超级管理员的路径很多（授权、停用、调部门、移动部门、改岗位……），
  逐条预判容易漏。
"""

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
        """可能增减超级管理员的写操作包在这里：先串行化，变更后校验，失败抛错由请求事务整体回滚。

        ★ 串行化避免「两个管理员同时撤销两位超级管理员，各自检查都通过」（权限设计 §09）。
        """
        await advisory_lock(self.session, "uc_super_guard")
        before = await self._active()
        yield
        await self.session.flush()
        after = await self._active()
        if before is None or after is None:  # 内置角色尚未同步（只在测试的空库里出现）
            return
        if before != after and not self._is_one_of(before):
            raise Forbidden("SUPER_ADMIN_ONLY", "只有超级管理员能增加、减少超级管理员")
        if not after:
            raise Conflict("LAST_SUPER_ADMIN", "该操作会导致没有可用的超级管理员")

    async def check_account(self, user_uuid: UUID) -> None:
        """这个人是超级管理员的话，操作人也得是。"""
        admins = await self._active()
        if admins and user_uuid in admins and not self._is_one_of(admins):
            raise Forbidden("SUPER_ADMIN_ONLY", "这个人是超级管理员，只有超级管理员能这样操作")

    def _is_one_of(self, admins: set[UUID]) -> bool:
        """操作人是不是超级管理员。不是人在操作（部署命令、运营中心补发首个管理员的密码）就不查：
        它们各有各的限制，也不经「用户管理员」这个角色。"""
        by = self.actor.user_uuid
        return by is None or by in admins

    async def _active(self) -> set[UUID] | None:
        """在职的超级管理员；内置角色还没同步是 None。"""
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
