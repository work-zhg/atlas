from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from uuid import UUID

from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import GwMarketAdoption, GwMarketModel, GwModel

__all__ = ["MarketRepository"]


class MarketRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def models(
        self, *, statuses: Sequence[str] | None = None, uuids: Collection[UUID] | None = None
    ) -> list[GwMarketModel]:
        stmt = select(GwMarketModel).order_by(GwMarketModel.created_at)
        if statuses:
            stmt = stmt.where(GwMarketModel.status.in_(statuses))
        if uuids is not None:
            stmt = stmt.where(GwMarketModel.uuid.in_(uuids))
        return list(await self._session.scalars(stmt))

    async def model(self, uuid: UUID) -> GwMarketModel | None:
        return await self._session.scalar(select(GwMarketModel).where(GwMarketModel.uuid == uuid))

    async def by_name(self, name: str) -> GwMarketModel | None:
        return await self._session.scalar(select(GwMarketModel).where(GwMarketModel.name == name))

    async def add_model(self, model: GwMarketModel) -> None:
        self._session.add(model)
        await self._session.flush()

    async def adoptions(self) -> list[GwMarketAdoption]:
        return list(
            await self._session.scalars(
                select(GwMarketAdoption).order_by(GwMarketAdoption.created_at)
            )
        )

    async def adoption(
        self, *, uuid: UUID | None = None, model_uuid: UUID | None = None
    ) -> GwMarketAdoption | None:
        where = (
            GwMarketAdoption.uuid == uuid
            if uuid is not None
            else GwMarketAdoption.market_model_uuid == model_uuid
        )
        return await self._session.scalar(select(GwMarketAdoption).where(where))

    async def adopters(self, model_uuid: UUID) -> list[GwMarketAdoption]:
        with TenantScope.system(SystemReason.OPS):
            return list(
                await self._session.scalars(
                    select(GwMarketAdoption).where(GwMarketAdoption.market_model_uuid == model_uuid)
                )
            )

    async def add_adoptions(self, rows: Iterable[GwMarketAdoption]) -> None:
        self._session.add_all(rows)
        await self._session.flush()

    async def delete_adoptions_of(self, model_uuid: UUID) -> None:
        with TenantScope.system(SystemReason.OPS):
            await self._session.execute(
                delete(GwMarketAdoption).where(GwMarketAdoption.market_model_uuid == model_uuid)
            )

    async def own_names(self) -> set[str]:
        return set(await self._session.scalars(select(GwModel.name)))

    async def used_by_tenants(self, name: str) -> int:
        with TenantScope.system(SystemReason.OPS):
            n = await self._session.scalar(
                select(func.count()).select_from(GwModel).where(GwModel.name == name)
            )
        return int(n or 0)
