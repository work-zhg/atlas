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

    async def lock_by_token(self, digest: str) -> Session | None:
        return await self.session.scalar(
            select(Session)
            .where(or_(Session.token_hash == digest, Session.prev_token_hash == digest))
            .with_for_update()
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
