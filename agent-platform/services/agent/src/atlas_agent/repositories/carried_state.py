from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy import Table, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import RunState

__all__ = ["CarriedStateRepository"]


class CarriedStateRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def load(self, run_id: UUID) -> dict[str, Any]:
        rows = await self._session.execute(
            select(RunState.key, RunState.value).where(RunState.run_uuid == run_id)
        )
        return {key: value for key, value in rows.all()}

    async def save(self, run_id: UUID, state: Mapping[str, Any]) -> None:
        if not state:
            return
        table = cast(Table, RunState.__table__)
        tenant = TenantScope.require()
        rows = [
            {"run_uuid": run_id, "key": key, "value": value, "tenant_uuid": tenant}
            for key, value in state.items()
        ]
        dialect = self._session.bind.dialect.name if self._session.bind else "postgresql"
        if dialect in ("mysql", "mariadb"):
            from sqlalchemy.dialects.mysql import insert as mysql_insert

            stmt: Any = mysql_insert(table).values(rows)
            stmt = stmt.on_duplicate_key_update(value=stmt.inserted.value, updated_at=func.now())
        else:
            from sqlalchemy.dialects.postgresql import insert as pg_insert

            stmt = pg_insert(table).values(rows)
            stmt = stmt.on_conflict_do_update(
                index_elements=["run_uuid", "key"],
                set_={"value": stmt.excluded.value, "updated_at": func.now()},
            )
        await self._session.execute(stmt)
