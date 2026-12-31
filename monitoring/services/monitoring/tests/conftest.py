from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

DB_URL = "postgresql+asyncpg://unit-test.invalid/atlas_monitoring_test"
OPS_KEY = "ops-test-key"
ALERT_TOKEN = "alert-test-token"
OPS_BOT = "https://bot.invalid/hook"

os.environ["ATLAS_MONITORING_DATABASE_URL"] = DB_URL
os.environ["ATLAS_MONITORING_OPS_API_KEY"] = OPS_KEY
os.environ["ATLAS_MONITORING_ALERT_TOKEN"] = ALERT_TOKEN
os.environ["ATLAS_MONITORING_OPS_BOT_URL"] = OPS_BOT


@pytest.fixture
async def city() -> AsyncIterator[Any]:
    from kit import City

    engine = create_async_engine(DB_URL)
    c = await City.build(async_sessionmaker(engine, expire_on_commit=False))
    yield c
    await c.aclose()
    await engine.dispose()
