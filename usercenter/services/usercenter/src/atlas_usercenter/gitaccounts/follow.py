from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any
from uuid import UUID

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

from ..db.models import User
from .sync import GitAccountSync

__all__ = ["GitAccountFollower"]

logger = logging.getLogger(__name__)

_KEY = "uc_git_users"


class GitAccountFollower:
    def __init__(self, sync: GitAccountSync) -> None:
        self._sync = sync
        self._users: set[UUID] = set()
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        event.listen(Session, "after_flush", self._flushed)
        event.listen(Session, "after_commit", self._committed)
        self._task = asyncio.create_task(self._run(), name="git-account-follower")

    async def stop(self) -> None:
        event.remove(Session, "after_flush", self._flushed)
        event.remove(Session, "after_commit", self._committed)
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    def _flushed(self, session: Session, _ctx: Any) -> None:
        users = {u.uuid for u in session.new if isinstance(u, User)} | {
            u.uuid
            for u in session.dirty
            if isinstance(u, User) and inspect(u).attrs.status.history.has_changes()
        }
        if users:
            session.info.setdefault(_KEY, set()).update(users)

    def _committed(self, session: Session) -> None:
        if session.in_nested_transaction():
            return
        if users := session.info.pop(_KEY, None):
            self._users |= users
            self._wake.set()

    async def _run(self) -> None:
        while True:
            await self._wake.wait()
            self._wake.clear()
            users, self._users = self._users, set()
            try:
                await self._sync.run_for(users)
            except Exception:
                logger.exception("新用户的 Git 账号没有马上开通，交给后台任务重试")
