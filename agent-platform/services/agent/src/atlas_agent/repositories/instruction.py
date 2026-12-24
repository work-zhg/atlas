"""InstructionRepository：instruction 表，按租户自动过滤（code-tenant-settings.html）。"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Instruction, InstructionScope
from ..db.session import fetch_one

__all__ = ["TENANT", "USER", "InstructionRepository"]

TENANT: InstructionScope = "tenant"
USER: InstructionScope = "user"


class InstructionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, scope: InstructionScope, owner: str) -> Instruction | None:
        return await fetch_one(
            self._session, Instruction, Instruction.scope == scope, Instruction.owner_id == owner
        )

    async def upsert(
        self, scope: InstructionScope, owner: str, content: str, *, actor: UUID
    ) -> Instruction:
        """整段覆盖（不提交，由调用方提交）。"""
        row = await self.get(scope, owner)
        if row is None:
            row = Instruction(scope=scope, owner_id=owner)
            self._session.add(row)
        row.content = content
        row.updated_by_uuid = actor
        row.updated_at = datetime.now(UTC)
        await self._session.flush()
        return row

    async def for_user(self, user_id: UUID | str) -> dict[str, str]:
        """{层: 内容}：租户的和这个人的，一次查出；没有的层不在里面。"""
        rows = await self._session.scalars(
            select(Instruction).where(
                ((Instruction.scope == TENANT) & (Instruction.owner_id == ""))
                | ((Instruction.scope == USER) & (Instruction.owner_id == str(user_id)))
            )
        )
        return {r.scope: r.content for r in rows}
