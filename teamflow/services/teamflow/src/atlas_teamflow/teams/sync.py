from __future__ import annotations

import logging
from collections.abc import Callable
from uuid import UUID

from atlas_tenancy import TenantSweep
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..errors import TFError
from ..outbound import acting_as
from .agents import AgentDirectory
from .models import DigitalEmployee
from .repository import TeamRepository

__all__ = ["AgentSync"]

log = logging.getLogger("atlas_teamflow.teams")


class AgentSync:
    def __init__(
        self,
        sessions: Callable[[], async_sessionmaker[AsyncSession]],
        directory: AgentDirectory,
    ) -> None:
        self._sessions = sessions
        self._directory = directory

    async def run(self) -> tuple[int, int]:
        async def fetch() -> list[tuple[UUID, UUID]]:
            async with self._sessions()() as s:
                return [(t, t) for t in await TeamRepository(s).tenants_with_agents()]

        return await TenantSweep.each(fetch, self._tenant)

    async def _tenant(self, _: UUID) -> None:
        async with self._sessions()() as s:
            by_owner: dict[UUID, list[DigitalEmployee]] = {}
            for row in await TeamRepository(s).every_agent():
                by_owner.setdefault(row.added_by, []).append(row)
            await s.commit()
            # 逐个：身份在请求头里，一个接入人一次；一个企业的接入人就几个团队管理员
            for owner, rows in by_owner.items():
                try:
                    with acting_as(owner):
                        cards = await self._directory.details([r.atlas_agent_id for r in rows])
                except TFError as exc:
                    log.warning("取不到 %s 接入的数字员工，下一轮再同步：%s", owner, exc.message)
                    continue
                for row in rows:
                    if card := cards.get(row.atlas_agent_id):
                        card.write_to(row)
            await s.commit()
