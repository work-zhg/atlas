from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Protocol
from uuid import UUID

from ..db.models import App, User

__all__ = ["AccessGuard", "AppAccess", "SessionRevoker"]


class SessionRevoker(Protocol):
    async def revoke(self, user_uuid: UUID, *, keep: UUID | None = None) -> None: ...


class AccessGuard(Protocol):
    def protect(self) -> AbstractAsyncContextManager[None]: ...

    async def check_account(self, user_uuid: UUID) -> None: ...


class AppAccess(Protocol):
    async def can_use(self, user: User, app: App) -> bool: ...
