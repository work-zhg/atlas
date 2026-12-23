"""在真的 PostgreSQL、Redis 上测：建随机名字的服务，用完连库带角色一起删掉。

★ 角色是整个 PostgreSQL 共用的，不分库；名字带随机后缀，不会碰到真的服务的账号。
"""

from __future__ import annotations

import os
import secrets
from collections.abc import AsyncIterator, Iterator
from typing import Any
from urllib.parse import urlsplit

import asyncpg
import pytest
from atlas_accounts.manager import AccountManager
from atlas_accounts.postgres import PostgresAccounts, Roles
from atlas_accounts.redis import ADMIN, RedisAccounts
from atlas_accounts.settings import RedisGrant, ServiceAccounts
from atlas_accounts.vault import Credential
from redis.asyncio import Redis

PG = urlsplit(os.environ.get("DATABASE_URL", "postgresql://atlas:atlas@localhost:5433/atlas_test"))
ADMIN_URL = f"postgresql://{PG.netloc}/postgres"
REDIS = "redis://" + urlsplit(os.environ.get("REDIS_URL", "redis://localhost:6380/15")).netloc


class MemoryVault:
    def __init__(self) -> None:
        self.items: dict[str, Credential] = {}
        self.writes = 0

    async def read(self, name: str) -> Credential | None:
        return self.items.get(name)

    async def write(self, name: str, credential: Credential) -> None:
        if self.items.get(name) != credential:
            self.writes += 1
        self.items[name] = credential


class World:
    """两个服务：a 有导出视图、用 Redis；b 是「别人」。"""

    def __init__(self) -> None:
        tag = secrets.token_hex(3)
        self.a, self.b = f"acct{tag}a", f"acct{tag}b"
        self.specs = {
            self.a: ServiceAccounts(
                database=f"{self.a}_test",
                connections=5,
                export=self.a,
                redis=RedisGrant(keys=(f"atlas:{self.a}:*",), channels=(f"atlas:{self.a}:*",)),
            ),
            self.b: ServiceAccounts(database=f"{self.b}_test", connections=5),
        }
        self.vault = MemoryVault()
        self.said: list[str] = []
        self.pg = PostgresAccounts(ADMIN_URL)
        self.redis = RedisAccounts(REDIS, secrets.token_hex(16))
        self.manager = AccountManager(
            self.specs,
            postgres=self.pg,
            redis=self.redis,
            vault=self.vault,
            say=self.said.append,
            settle_s=0,
            drain_s=2,
            poll_s=0.05,
        )

    async def login(self, credential: Credential, service: str | None = None) -> Any:
        database = self.specs[service or self.a].database
        return await asyncpg.connect(
            f"postgresql://{PG.hostname}:{PG.port}/{database}",
            user=credential.username,
            password=credential.password,
        )

    async def admin(self, database: str = "postgres") -> Any:
        return await asyncpg.connect(f"postgresql://{PG.netloc}/{database}")


@pytest.fixture
async def world() -> AsyncIterator[World]:
    w = World()
    yield w
    conn = await w.admin()
    for name, spec in w.specs.items():
        await conn.execute(f'DROP DATABASE IF EXISTS "{spec.database}" WITH (FORCE)')
        roles = Roles(name, spec.export)
        for role in (*roles.runtime, roles.app, roles.migrate, roles.reader, roles.owner):
            if role:
                await conn.execute(f'DROP ROLE IF EXISTS "{role}"')
    await conn.close()
    redis = Redis.from_url(REDIS)
    await redis.execute_command("ACL", "DELUSER", ADMIN, w.a, w.b)
    await redis.aclose()


@pytest.fixture(autouse=True)
def _no_output(capsys: pytest.CaptureFixture[str]) -> Iterator[None]:
    yield
    capsys.readouterr()
