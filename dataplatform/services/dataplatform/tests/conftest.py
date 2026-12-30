from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import mock_pg
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

META_URL = "postgresql+asyncpg://unit-test.invalid/atlas_dataplatform_test"
OPS_KEY = "ops-test-key"
READER_KEY = "reader-test-key"
ALERT_KEY = "alert-test-key"

os.environ["ATLAS_DATAPLATFORM_DATABASE_URL"] = META_URL
os.environ["ATLAS_DATAPLATFORM_OPS_API_KEY"] = OPS_KEY
os.environ["ATLAS_DATAPLATFORM_READER_KEY"] = READER_KEY
os.environ["ATLAS_DATAPLATFORM_ALERT_KEY"] = ALERT_KEY


def _downstream(params: dict[str, Any]) -> tuple[list[str], list[tuple[Any, ...]]]:
    links = mock_pg.rows("dp_run_upstream")
    found: list[Any] = []
    todo = [params["r"]]
    while todo:
        up = todo.pop()
        new = [r["run_uuid"] for r in links if r["upstream_run_uuid"] == up]
        new = [u for u in new if u not in found]
        found += new
        todo += new
    return ["run_uuid"], [(u,) for u in found]


@pytest.fixture
async def sessions() -> AsyncIterator[object]:
    mock_pg.on_sql("WITH RECURSIVE d(run_uuid)", _downstream)
    engine = create_async_engine(META_URL)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
def business(monkeypatch: pytest.MonkeyPatch) -> Any:
    from atlas_dataplatform.catalog import reader
    from business import Business

    b = Business()
    monkeypatch.setattr(reader.asyncpg, "connect", b.connect)
    return b


@pytest.fixture
async def world(sessions: Any, business: Any) -> AsyncIterator[Any]:
    from world import World

    w = await World.build(sessions, business)
    yield w
    await w.aclose()
