from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
from atlas_logquery.db.session import Sessions
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

DB_URL = "postgresql+asyncpg://unit-test.invalid/atlas_logquery_test"
OPS_KEY = "ops-test-key"

os.environ["ATLAS_LOGQUERY_DATABASE_URL"] = DB_URL
os.environ["ATLAS_LOGQUERY_OPS_API_KEY"] = OPS_KEY


@pytest.fixture
async def sessions() -> AsyncIterator[Sessions]:
    engine = create_async_engine(DB_URL)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()
