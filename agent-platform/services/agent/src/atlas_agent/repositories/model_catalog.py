from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ModelCatalog


class ModelCatalogRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_all(self) -> list[ModelCatalog]:
        stmt = select(ModelCatalog).order_by(ModelCatalog.model)
        result = await self._session.execute(stmt)
        return list(result.scalars())

    async def context_window(self, model: str) -> int | None:
        stmt = select(ModelCatalog.context_window).where(ModelCatalog.model == model)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def limits(self, model: str) -> tuple[int, int] | None:
        stmt = select(ModelCatalog.context_window, ModelCatalog.max_output_tokens).where(
            ModelCatalog.model == model
        )
        row = (await self._session.execute(stmt)).first()
        return (int(row[0]), int(row[1])) if row else None

    async def supports_cache(self, model: str) -> bool:
        stmt = select(ModelCatalog.supports_cache).where(ModelCatalog.model == model)
        return bool((await self._session.execute(stmt)).scalar_one_or_none())
