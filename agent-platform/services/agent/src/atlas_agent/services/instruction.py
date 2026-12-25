from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Instruction, InstructionScope
from ..repositories.instruction import TENANT, USER, InstructionRepository

__all__ = ["MAX_CHARS", "TENANT", "USER", "InstructionService", "owner_of"]

MAX_CHARS = 10_000


def owner_of(scope: InstructionScope, uid: UUID) -> str:
    return "" if scope == TENANT else str(uid)


class InstructionService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = InstructionRepository(session)

    async def get(self, scope: InstructionScope, owner: str) -> Instruction | None:
        return await self.repo.get(scope, owner)

    async def put(
        self, scope: InstructionScope, owner: str, content: str, *, actor: UUID
    ) -> Instruction:
        return await self.repo.upsert(scope, owner, content, actor=actor)

    async def for_user(self, user_id: UUID | str) -> tuple[str, str]:
        got = await self.repo.for_user(user_id)
        return got.get(TENANT, ""), got.get(USER, "")
