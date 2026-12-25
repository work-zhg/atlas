from __future__ import annotations

from pathlib import Path

import atlas_appconfig
import atlas_opsapi
from atlas_lifecycle import ServiceSchema
from sqlalchemy.ext.asyncio import AsyncEngine

from ..config_carryover import carry_over

__all__ = ["SCHEMA", "carry_over_params"]


SCHEMA = ServiceSchema(
    Path(__file__).resolve().parents[1] / "migrations",
    embedded=(atlas_appconfig.SCHEMA, atlas_opsapi.SCHEMA),
)


async def carry_over_params(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(carry_over)
