from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, ClassVar
from uuid import UUID

from atlas_tenancy import PurgeReport, SystemReason, TenantDataPurge, TenantOwned, TenantScope

from .db import setup_table
from .job_board import DatabaseJobBoard
from .setup import SetupItem, SetupLedger

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = ["Rejected", "TenantLifecycle"]


class Rejected(Exception):
    pass


class TenantLifecycle(ABC):
    purge_order: ClassVar[Sequence[type[TenantOwned]]] = ()
    setup_items: Sequence[SetupItem] = ()

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        *,
        base: type | None = None,
        budget: int = 5000,
    ) -> None:
        self._sessions = sessions
        self._purge = TenantDataPurge(self.purge_order, base=base) if self.purge_order else None
        self.budget = budget

    @abstractmethod
    async def create(self, tenant_uuid: UUID, params: dict[str, Any]) -> None: ...

    async def delete_external(self, tenant_uuid: UUID, budget: int) -> PurgeReport:
        return PurgeReport()

    def setup_ledger(self) -> SetupLedger:
        return SetupLedger(self._sessions)

    def job_board(self) -> DatabaseJobBoard:
        return DatabaseJobBoard(self._sessions)

    async def delete(self, tenant_uuid: UUID) -> PurgeReport:
        with TenantScope.enter(tenant_uuid):
            report = await self.delete_external(tenant_uuid, self.budget)
        if report.remaining:
            return report
        async with self._sessions() as session:
            with TenantScope.system(SystemReason.OPS):
                if self._purge is not None:
                    report.merge(await self._purge.batch(session, tenant_uuid, self.budget))
                if not report.remaining:
                    gone = await SetupLedger.purge(session, tenant_uuid)
                    if gone:
                        report.deleted[setup_table.name] = gone
            await session.commit()
        return report
