from __future__ import annotations

import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import batched
from typing import Any
from uuid import UUID

import httpx
from atlas_base import utcnow
from atlas_servicekit import Sessions, transaction
from sqlalchemy import and_, case, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..catalog.enablement import tenant_can_use
from ..db.models import App, GitAccount, Tenant, User
from ..kernel.tenancy import platform_scope
from ..settings import UCSettings
from ..states import Status
from .client import CodeRepoClient, CodeRepoFailed, GitSubject, GitTenant, PlatformGitOff

__all__ = ["GitAccountSync"]

logger = logging.getLogger(__name__)

CODE_REPO = "coderepo"
BATCH = 40
PER_CALL = 10
LEASE = timedelta(minutes=5)
RETRY_FIRST = timedelta(seconds=15)
RETRY_MAX = timedelta(minutes=10)


@dataclass(frozen=True)
class _Due:
    tenant: GitTenant
    subject: GitSubject
    status: str
    attempts: int


def _wait(attempts: int) -> timedelta:
    return min(RETRY_FIRST * 2 ** min(attempts, 10), RETRY_MAX)


class GitAccountSync:
    def __init__(
        self,
        sessions: Sessions,
        settings: UCSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._transport = transport
        self._paused_until: datetime | None = None

    async def run_for(self, users: Collection[UUID]) -> None:
        while await self.run_once(users):
            pass

    async def run_once(self, only: Collection[UUID] | None = None) -> int:
        url = self._settings.coderepo_url.strip()
        if not url or (self._paused_until is not None and utcnow() < self._paused_until):
            return 0
        client = CodeRepoClient(url, transport=self._transport)
        async with transaction(self._sessions) as session:
            with platform_scope(session):
                due = await self._claim(session, utcnow(), only)
        by_tenant: dict[GitTenant, list[_Due]] = {}
        for item in due:
            by_tenant.setdefault(item.tenant, []).append(item)
        try:
            # 逐个：一次请求只能是一家企业的，而且每批开通完就记下来，中途停了不用重做
            for tenant, items in by_tenant.items():
                for part in batched(items, PER_CALL, strict=False):
                    await self._send(client, tenant, part)
        except PlatformGitOff:
            logger.info("代码仓库还没有配置平台的 Gitea，过 %s 再问", RETRY_MAX)
            self._paused_until = utcnow() + RETRY_MAX
        return len(due)

    async def _claim(
        self, session: AsyncSession, now: datetime, only: Collection[UUID] | None = None
    ) -> list[_Due]:
        code_repo = await session.scalar(select(App).where(App.code == CODE_REPO))
        if code_repo is None or code_repo.status != Status.ACTIVE:
            return []
        usable = tenant_can_use(code_repo)
        wanted = case((usable, User.status), else_=Status.DISABLED)
        rows = (
            await session.execute(
                select(
                    User.uuid,
                    User.account,
                    User.name,
                    wanted.label("wanted"),
                    Tenant.uuid.label("tenant_uuid"),
                    Tenant.code.label("tenant_code"),
                    Tenant.name.label("tenant_name"),
                    GitAccount.attempts,
                )
                .join(Tenant, Tenant.uuid == User.tenant_uuid)
                .outerjoin(GitAccount, GitAccount.user_uuid == User.uuid)
                .where(
                    or_(and_(GitAccount.status.is_(None), usable), GitAccount.status != wanted),
                    or_(GitAccount.retry_at.is_(None), GitAccount.retry_at <= now),
                    *([] if only is None else [User.uuid.in_(list(only))]),
                )
                .order_by(case((wanted == Status.DISABLED, 0), else_=1), User.id)
                .limit(BATCH)
            )
        ).all()
        if not rows:
            return []
        stmt = pg_insert(GitAccount).values(
            [
                {"user_uuid": r.uuid, "tenant_uuid": r.tenant_uuid, "retry_at": now + LEASE}
                for r in rows
            ]
        )
        mine = set(
            await session.scalars(
                stmt.on_conflict_do_update(
                    index_elements=["user_uuid"],
                    set_={"retry_at": stmt.excluded.retry_at},
                    where=or_(GitAccount.retry_at.is_(None), GitAccount.retry_at <= now),
                ).returning(GitAccount.user_uuid)
            )
        )
        return [
            _Due(
                tenant=GitTenant(r.tenant_uuid, r.tenant_code, r.tenant_name),
                subject=GitSubject(r.uuid, r.account, r.name, r.wanted == Status.ACTIVE),
                status=r.wanted,
                attempts=r.attempts or 0,
            )
            for r in rows
            if r.uuid in mine
        ]

    async def _send(self, client: CodeRepoClient, tenant: GitTenant, items: Sequence[_Due]) -> None:
        try:
            errors = await client.sync(tenant, [i.subject for i in items])
        except PlatformGitOff:
            raise
        except CodeRepoFailed as exc:
            errors = dict.fromkeys((i.subject.uuid for i in items), str(exc))
        failed = {uid: why for uid, why in errors.items() if why}
        if failed:
            logger.warning(
                "企业 %s 有 %d 个用户没开通 Git 账号：%s",
                tenant.code,
                len(failed),
                next(iter(failed.values())),
            )
        now = utcnow()
        done = [i for i in items if i.subject.uuid in errors and i.subject.uuid not in failed]
        rows = [self._row(i, now, status=i.status) for i in done] + [
            self._row(i, now, error=failed[i.subject.uuid])
            for i in items
            if i.subject.uuid in failed
        ]
        if not rows:
            return
        async with transaction(self._sessions) as session:
            with platform_scope(session):
                await self._save(session, rows)

    @staticmethod
    def _row(
        item: _Due, now: datetime, *, status: str | None = None, error: str | None = None
    ) -> dict[str, Any]:
        return {
            "user_uuid": item.subject.uuid,
            "tenant_uuid": item.tenant.uuid,
            "status": status,
            "attempts": 0 if error is None else item.attempts + 1,
            "retry_at": None if error is None else now + _wait(item.attempts),
            "error": error[:300] if error else None,
            "updated_at": now,
        }

    @staticmethod
    async def _save(session: AsyncSession, rows: list[dict[str, Any]]) -> None:
        stmt = pg_insert(GitAccount).values(rows)
        new = stmt.excluded
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=["user_uuid"],
                set_={
                    "status": case((new.error.is_(None), new.status), else_=GitAccount.status),
                    "attempts": new.attempts,
                    "retry_at": new.retry_at,
                    "error": new.error,
                    "updated_at": new.updated_at,
                },
            )
        )
