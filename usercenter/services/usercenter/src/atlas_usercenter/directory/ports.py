"""人员与组织要求别的领域做的事（扩展点）。

★ 依赖只往一个方向：登录与会话、角色授权、应用目录认识人员与组织，反过来不行。这里只写要求，
  由它们实现，装配在 assembly.py。
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID

from ..db.models import App, User

__all__ = ["AccessGuard", "AppAccess", "SessionRevoker"]


class SessionRevoker(Protocol):
    """登录与会话实现（auth/sessions.py）。"""

    async def revoke(self, user_uuid: UUID, *, keep: UUID | None = None) -> None:
        """在当前事务里作废一个人的全部登录会话；keep 留下的那个除外。"""


class AccessGuard(Protocol):
    """角色授权实现（authz/super_admin.py）。"""

    def protect(self) -> AbstractAsyncContextManager[None]:
        """包住可能增减超级管理员的改动：先串行化，做完检查还有没有、操作人有没有资格改，
        不行就抛错回滚。"""

    async def check_account(self, user_uuid: UUID) -> None:
        """动这个人的账号之前（之后也行，会回滚）：他是超级管理员的话，操作人也得是，否则抛错。"""


class AppAccess(Protocol):
    """应用目录实现（catalog/enablement.py）。"""

    async def can_use(self, user: User, app: App) -> bool:
        """这个人能不能用这个应用。"""
