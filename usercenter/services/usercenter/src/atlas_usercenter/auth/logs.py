"""登录记录（uc_login_log）：每次尝试都记，企业代码不对的也记（这时没有企业）。"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..common import Page
from ..db.models import LoginLog, User
from ..db.types import utcnow
from ..kernel.tenancy import current_tenant

__all__ = ["LoginLogs"]


class LoginLogs:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def add(
        self, account: str, user: User | None, ip: str | None, ok: bool, reason: str | None = None
    ) -> None:
        self.session.add(
            LoginLog(
                tenant_uuid=current_tenant(self.session),
                user_uuid=user.uuid if user else None,
                account=account[:64],
                ip=ip,
                ok=ok,
                reason=reason,
            )
        )

    async def of(self, uuid: UUID, page: Page) -> tuple[list[LoginLog], int]:
        """最近 90 天的登录记录、一共多少条。"""
        since = utcnow() - timedelta(days=90)
        mine = (LoginLog.user_uuid == uuid, LoginLog.occurred_at >= since)
        total = await self.session.scalar(select(func.count()).select_from(LoginLog).where(*mine))
        logs = list(
            await self.session.scalars(
                select(LoginLog)
                .where(*mine)
                .order_by(LoginLog.occurred_at.desc())
                .offset(page.offset)
                .limit(page.limit)
            )
        )
        return logs, total or 0
