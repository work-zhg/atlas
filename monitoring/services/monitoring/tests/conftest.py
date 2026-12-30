from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

DB_URL = "postgresql+asyncpg://unit-test.invalid/atlas_monitoring_test"
OPS_KEY = "ops-test-key"
ALERT_TOKEN = "alert-test-token"

os.environ["ATLAS_MONITORING_DATABASE_URL"] = DB_URL
os.environ["ATLAS_MONITORING_OPS_API_KEY"] = OPS_KEY
os.environ["ATLAS_MONITORING_ALERT_TOKEN"] = ALERT_TOKEN


@pytest.fixture
async def world() -> AsyncIterator[Any]:
    from fakes import World

    engine = create_async_engine(DB_URL)
    w = await World.build(async_sessionmaker(engine, expire_on_commit=False))
    yield w
    await w.m.aclose()
    await engine.dispose()


@pytest.fixture
async def city(world: Any) -> AsyncIterator[Any]:
    from business_kit import City

    c = await City.build(world)
    yield c
    await c.aclose()
