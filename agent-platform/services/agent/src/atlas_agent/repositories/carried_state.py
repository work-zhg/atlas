"""CarriedStateRepository：跨段的图 state（run_state 表），按 run 隔离。

★ 只存各领域显式登记的字段（现在只有工具面的 todos）；没有 checkpointer，其余 state
每段从消息表重建。
"""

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
        """这个 run 落过库的图 state（run_state 表），续跑与接管时交回图。全新的 run 返回 {}。"""
        rows = await self._session.execute(
            select(RunState.key, RunState.value).where(RunState.run_uuid == run_id)
        )
        return {key: value for key, value in rows.all()}

    async def save(self, run_id: UUID, state: Mapping[str, Any]) -> None:
        """逐键 upsert：只写传进来的键，别的键不动。

        ★ 必须与检查点（或段收尾）在同一个事务里：接管者从最后一个检查点接着跑，
          state 要与那时落库的消息对得上。
        """
        if not state:
            return
        table = cast(Table, RunState.__table__)
        # Core 的批量 upsert 不经过 flush，租户要自己写（atlas_tenancy）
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
