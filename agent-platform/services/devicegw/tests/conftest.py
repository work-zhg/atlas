"""设备网关测试的夹具：真的 uvicorn、Redis 15 号库（只清 devicegw: 开头的键）。

★ 系统参数放在独立测试库 atlas_devicegw_test（不碰开发库）：每个测试前清掉应用配置的表，
  上一个测试改过的参数不会留给下一个。
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
import redis.asyncio as aioredis
import uvicorn
from atlas_appconfig import upgrade
from atlas_devicegw.app import create_app
from atlas_devicegw.settings import GatewaySettings
from gw_kit import OPS_KEY, REDIS_URL, Gateway, Upstream, agent_api
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

TEST_DB = "atlas_devicegw_test"
_ADMIN_URL = "postgresql+asyncpg://atlas:atlas@localhost:5433/postgres"
TEST_URL = f"postgresql+asyncpg://atlas:atlas@localhost:5433/{TEST_DB}"


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    async def ensure() -> None:
        admin = create_async_engine(_ADMIN_URL, isolation_level="AUTOCOMMIT", poolclass=NullPool)
        async with admin.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB}
            )
            if not exists:
                await conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
        await admin.dispose()
        engine = create_async_engine(TEST_URL, poolclass=NullPool)
        async with engine.begin() as conn:
            await conn.run_sync(upgrade)
        await engine.dispose()

    asyncio.run(ensure())
    yield


async def _clear_params() -> None:
    engine = create_async_engine(TEST_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM app_config_revision"))
        await conn.execute(text("DELETE FROM app_config"))
    await engine.dispose()


@pytest.fixture
async def redis() -> AsyncIterator[aioredis.Redis]:
    r = aioredis.from_url(REDIS_URL)
    await _clear(r)
    yield r
    await _clear(r)
    await r.aclose()


async def _clear(r: aioredis.Redis) -> None:
    keys = [k async for k in r.scan_iter("devicegw:*")]
    if keys:
        await r.delete(*keys)


@pytest.fixture
async def gateway(redis: aioredis.Redis) -> AsyncIterator[Gateway]:
    await _clear_params()
    upstream = Upstream()
    settings = GatewaySettings(
        _env_file=None,
        database_url=TEST_URL,
        ops_api_key=OPS_KEY,
        redis_url=REDIS_URL,
        agent_url="http://agent",
        public_url="https://atlas.example/device-api",
        instance_url="http://gw-1:8095",
        internal_token="internal-secret",
        presence_ttl_s=30,
        stall_s=2.0,
    )
    app = create_app(
        settings,
        redis=redis,
        agent_transport=httpx.MockTransport(agent_api),
        proxy_transport=httpx.MockTransport(upstream),
    )
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield Gateway(f"http://127.0.0.1:{port}", f"ws://127.0.0.1:{port}", upstream, settings, app)
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 5)
