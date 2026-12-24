"""持久指令（doc/context-management-design.html §10）：租户（租户管理员）与用户（个人偏好）两层。

    管理接口  api/v1/instructions.py（个人的自己改；租户的要 settings:manage）
    运行时    executor/context.py 每轮开始时读一次（for_user）

★ 每层有长度上限：指令每轮都进上下文，塞太多既贵又稀释注意力。
★ 没有平台租户（c4-model/agent/code-tenant-settings.html）：原来的平台指令成了每个租户一份的租户
  指令（迁移 0049 把 scope 从 platform 改成 tenant）；instruction 是租户表，按租户自动过滤。
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Instruction, InstructionScope
from ..repositories.instruction import TENANT, USER, InstructionRepository

__all__ = ["MAX_CHARS", "TENANT", "USER", "InstructionService", "owner_of"]

#: 每层的字符上限（约 4k tokens）
MAX_CHARS = 10_000


def owner_of(scope: InstructionScope, uid: UUID) -> str:
    """租户指令每个租户一份（owner 为空串）；个人指令一人一份。"""
    return "" if scope == TENANT else str(uid)


class InstructionService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = InstructionRepository(session)

    async def get(self, scope: InstructionScope, owner: str) -> Instruction | None:
        return await self.repo.get(scope, owner)

    async def put(
        self, scope: InstructionScope, owner: str, content: str, *, actor: UUID
    ) -> Instruction:
        """整段覆盖（不提交，由调用方提交）。"""
        return await self.repo.upsert(scope, owner, content, actor=actor)

    async def for_user(self, user_id: UUID | str) -> tuple[str, str]:
        """运行时：(租户指令, 该用户的个人指令)，没有的为空串。"""
        got = await self.repo.for_user(user_id)
        return got.get(TENANT, ""), got.get(USER, "")
