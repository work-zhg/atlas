"""两个服务的账号：PostgreSQL 是内存里的假集群（fake_pg），Redis 是 unit_env 的假 Redis。"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import asyncpg
import pytest
from atlas_accounts.manager import AccountManager
from atlas_accounts.postgres import PostgresAccounts
from atlas_accounts.redis import RedisAccounts
from atlas_accounts.settings import RedisGrant, ServiceAccounts
from atlas_accounts.vault import Credential
from fake_pg import ADMIN, Cluster

PG = "postgresql://pg.test:5432"
REDIS = "redis://redis.test:6379"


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
        self.cluster = Cluster()
        self.a, self.b = "accta", "acctb"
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
        self.pg = PostgresAccounts(f"postgresql://{ADMIN}@pg.test:5432/postgres")
        self.redis = RedisAccounts(REDIS, "admin-pw")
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
            f"{PG}/{database}", user=credential.username, password=credential.password
        )

    def rights(self, role: str, table: str, schema: str = "public") -> set[str]:
        return self.cluster.rights(role, self.specs[self.a].database, table, schema)


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()
    monkeypatch.setattr(asyncpg, "connect", w.cluster.connect)
    return w


@pytest.fixture(autouse=True)
def _no_output(capsys: pytest.CaptureFixture[str]) -> Iterator[None]:
    yield
    capsys.readouterr()
