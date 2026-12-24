"""登录会话的读写（uc_session）：只有这里碰这张表。实现人员与组织的 SessionRevoker。"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Session
from ..security import hash_token, new_token

__all__ = ["SessionStore"]


class SessionStore:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def open(self, user_uuid: UUID, ip: str | None, days: int) -> tuple[Session, str]:
        """建一个会话 → (会话, 刷新令牌明文)。到期从现在算起，之后轮换不延长。"""
        raw = new_token()
        sess = Session(
            token_hash=hash_token(raw),
            user_uuid=user_uuid,
            ip=ip,
            expires_at=utcnow() + timedelta(days=days),
        )
        self.session.add(sess)
        await self.session.flush()
        return sess, raw

    async def by_token(self, digest: str) -> Session | None:
        """按刷新令牌找：当前的，或轮换前的那一个。"""
        return await self.session.scalar(
            select(Session).where(
                or_(Session.token_hash == digest, Session.prev_token_hash == digest)
            )
        )

    async def alive(self, session_uuid: UUID) -> bool:
        return bool(
            await self.session.scalar(select(Session.uuid).where(Session.uuid == session_uuid))
        )

    async def delete(self, sess: Session) -> None:
        await self.session.delete(sess)
        await self.session.flush()

    async def delete_by_token(self, digest: str) -> None:
        await self.session.execute(
            delete(Session).where(
                or_(Session.token_hash == digest, Session.prev_token_hash == digest)
            )
        )

    async def delete_by_uuid(self, session_uuid: UUID) -> None:
        await self.session.execute(delete(Session).where(Session.uuid == session_uuid))

    async def revoke(self, user_uuid: UUID, *, keep: UUID | None = None) -> None:
        stmt = delete(Session).where(Session.user_uuid == user_uuid)
        if keep is not None:
            stmt = stmt.where(Session.uuid != keep)
        await self.session.execute(stmt)
