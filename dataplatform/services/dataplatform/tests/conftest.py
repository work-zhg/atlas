"""数据平台测试夹具。

★ 元数据库用独立的测试库 atlas_dataplatform_test，业务库用 atlas_dataplatform_src_test（在里面开导出
  视图），都在本机 PostgreSQL 上，每个用例前清空；不碰开发库。
★ KMS 是客户端库的 LocalKms；报表平台、K8s 是进程内的替身（fakes.py）。
★ 分析库：调度、运行、发布这些用内存替身（fakes.FakeWarehouse）；标了 starrocks 的用例连真的
  StarRocks，地址是 ATLAS_TEST_STARROCKS（默认 127.0.0.1:19030），连不上就跳过。起一个：

    docker run -d --name dp-test-sr -p 127.0.0.1:19030:9030 -p 127.0.0.1:18030:8030 \\
      starrocks/allin1-ubuntu:4.1.9

  ★ 只能指向专门给测试用的一套：用例会清空 ods、dw 两个库。
"""

from __future__ import annotations

import asyncio
import os
import socket
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

_BASE = "postgresql+asyncpg://atlas:atlas@localhost:5433"
#: 几组用例同时跑时各用各的库：ATLAS_TEST_SLOT=2 uv run pytest …
_SLOT = os.environ.get("ATLAS_TEST_SLOT", "")
META_URL = f"{_BASE}/atlas_dataplatform{_SLOT}_test"
SOURCE_DB = f"atlas_dataplatform_src{_SLOT}_test"
SOURCE_URL = f"{_BASE}/{SOURCE_DB}"
OPS_KEY = "ops-test-key"
READER_KEY = "reader-test-key"
SR_ROOT_PASSWORD = "root-test-1"

os.environ["ATLAS_DATAPLATFORM_DATABASE_URL"] = META_URL
os.environ["ATLAS_DATAPLATFORM_OPS_API_KEY"] = OPS_KEY
os.environ["ATLAS_DATAPLATFORM_READER_KEY"] = READER_KEY


def starrocks_address() -> tuple[str, int]:
    host, _, port = os.environ.get("ATLAS_TEST_STARROCKS", "127.0.0.1:19030").partition(":")
    return host, int(port or 9030)


def _reachable() -> bool:
    try:
        with socket.create_connection(starrocks_address(), timeout=1):
            return True
    except OSError:
        return False


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "starrocks: 连真的 StarRocks，连不上就跳过")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    marked = [i for i in items if i.get_closest_marker("starrocks")]
    if marked and not _reachable():
        skip = pytest.mark.skip(reason=f"没有测试用的 StarRocks（{starrocks_address()}）")
        for item in marked:
            item.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def _databases() -> Iterator[None]:
    async def ensure() -> None:
        engine = create_async_engine(f"{_BASE}/postgres", isolation_level="AUTOCOMMIT")
        async with engine.connect() as conn:
            for name in (META_URL.rsplit("/", 1)[1], SOURCE_DB):
                if not await conn.scalar(
                    text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}
                ):
                    await conn.execute(text(f"CREATE DATABASE {name}"))
        await engine.dispose()

    asyncio.run(ensure())
    from atlas_dataplatform.__main__ import migrate

    migrate()
    yield


@pytest.fixture
async def sessions(_databases: None) -> AsyncIterator[object]:
    """空的元数据库。"""
    from atlas_dataplatform.db.models import Base
    from sqlalchemy.ext.asyncio import async_sessionmaker

    engine = create_async_engine(META_URL)
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY"))
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def business(_databases: None) -> AsyncIterator[Any]:
    """空的业务库，六张导出视图都开好了。"""
    from business import Business

    engine = create_async_engine(SOURCE_URL)
    b = Business(engine)
    await b.reset()
    yield b
    await engine.dispose()


@pytest.fixture
async def world(sessions: Any, business: Any) -> AsyncIterator[Any]:
    """装好的数据平台：真的元数据库、真的业务库，分析库、K8s、报表平台是替身。"""
    from world import World

    w = await World.build(sessions, business)
    yield w
    await w.aclose()
