"""代码仓库测试夹具。

★ 独立的测试库 atlas_coderepo_test（不碰开发库），每个用例前清空。
★ 用户中心、GitLab 是进程内的替身（fakes.py）；KMS 是客户端库的 LocalKms，不连真服务，
  也不会读到 .env 里的地址。
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from atlas_kmsclient import KmsClient, LocalKms
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519 as ed
from fakes import FakeGitLab, FakeUserCenter, Hosts, Person, seed_company
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

TEST_DB = "atlas_coderepo_test"
_ADMIN_URL = "postgresql+asyncpg://atlas:atlas@localhost:5433/postgres"
TEST_URL = f"postgresql+asyncpg://atlas:atlas@localhost:5433/{TEST_DB}"
OPS_KEY = "ops-test-key"

LOCAL_KMS = LocalKms()


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    overrides = {
        "ATLAS_CODEREPO_DATABASE_URL": TEST_URL,
        "ATLAS_CODEREPO_OPS_API_KEY": OPS_KEY,
        "ATLAS_CODEREPO_CORS_ORIGINS": "[]",
    }
    saved = {k: os.environ.get(k) for k in overrides}
    os.environ.update(overrides)

    async def _ensure() -> None:
        engine = create_async_engine(_ADMIN_URL, isolation_level="AUTOCOMMIT")
        async with engine.connect() as conn:
            if not await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB}
            ):
                await conn.execute(text(f"CREATE DATABASE {TEST_DB}"))
        await engine.dispose()

    asyncio.run(_ensure())
    from atlas_coderepo.__main__ import migrate
    from atlas_coderepo.settings import get_settings

    get_settings.cache_clear()
    # 系统参数（settings.py 的 param 字段）不读环境变量：建好设置后直接写上
    get_settings().uc_base_url = "http://uc"
    get_settings().kms_url = "http://kms.invalid"
    migrate()
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
async def _clean() -> AsyncIterator[None]:
    from atlas_coderepo.db.session import get_engine, get_sessionmaker
    from atlas_coderepo.settings import get_settings

    assert get_settings().database_url.endswith("/" + TEST_DB)
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    async with get_sessionmaker()() as s:
        await s.execute(text("TRUNCATE cr_account, cr_instance"))
        await s.commit()
    yield
    await get_engine().dispose()


@dataclass
class Env:
    app: FastAPI
    http: httpx.AsyncClient
    uc: FakeUserCenter
    gl: FakeGitLab
    hosts: Hosts
    #: 「全部实例」Owner：总管理员
    admin: Person
    #: 没有实例权限、在 GitLab 群组 platform 上是维护者
    zhou: Person
    zhao: Person
    chen: Person
    sun: Person
    wang: Person
    #: 代码审查助手，所有者周景行
    bot: Person

    @staticmethod
    def as_(p: Person) -> dict[str, str]:
        return {"X-Uid": p.uid, "X-Tenant-Id": str(p.tenant), "X-Caller-App": "gateway"}

    @staticmethod
    def atlas(p: Person) -> dict[str, str]:
        return {"X-Uid": p.uid, "X-Tenant-Id": str(p.tenant), "X-Caller-App": "atlas"}

    async def connect_gitlab(self, **over: Any) -> dict[str, Any]:
        body = {
            "kind": "gitlab",
            "name": "公司 GitLab",
            "base_url": self.gl.base_url,
            "secret": "glpat-admin-3f9a",
            "agent_mail_domain": "noreply.company.com",
            **over,
        }
        r = await self.http.post("/v1/instances", json=body, headers=self.as_(self.admin))
        assert r.status_code == 201, r.text
        return r.json()

    async def link(self, instance: str, person: Person, remote_user_id: int) -> None:
        r = await self.http.post(
            f"/v1/instances/{instance}/members/{person.uid}/account/link",
            json={"remote_user_id": str(remote_user_id)},
            headers=self.as_(self.admin),
        )
        assert r.status_code == 200, r.text


def new_keypair() -> tuple[str, str]:
    """→ (OpenSSH 公钥一行，不带备注；PEM 私钥)。"""
    key = ed.Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH
    )
    private = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.OpenSSH,
        serialization.NoEncryption(),
    )
    return public.decode(), private.decode()


@pytest.fixture
def ed25519() -> str:
    return new_keypair()[0]


def make_app(uc: FakeUserCenter, hosts: Hosts) -> FastAPI:
    from atlas_coderepo.api.app import create_app
    from atlas_coderepo.settings import get_settings

    return create_app(
        settings=get_settings(),
        uc_transport=httpx.ASGITransport(app=uc.app()),
        host_transport=hosts,
        kms=KmsClient(LOCAL_KMS),
    )


@pytest.fixture
async def env() -> AsyncIterator[Env]:
    uc = FakeUserCenter()
    gl = FakeGitLab()
    seed_company(gl)
    hosts = Hosts({gl.host: gl.app()})
    admin = uc.add("李工", "ligong", email="li.gong@company.com", all_level="OWNER", uid="u-li")
    zhou = uc.add("周景行", "zhou.jx", email="zhou.jx@company.com", uid="u-zhou")
    zhao = uc.add("赵强", "zhaoq", email="zhao.q@company.com", uid="u-zhao")
    chen = uc.add("陈晨", "chen.c", email="chen.c@company.com", uid="u-chen")
    sun = uc.add(
        "孙磊", "sunlei", email="sun.l@company.com", uid="00000000-0000-7000-8000-00000000050e"
    )
    wang = uc.add(
        "王芳",
        "wangfang",
        email="wang.fang@company.com",
        uid="00000000-0000-7000-8000-0000000000a9",
    )
    bot = uc.add("代码审查助手", "d-review", kind="digital", owner_uid=zhou.uid, uid="d-review")
    app = make_app(uc, hosts)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://coderepo"
    ) as http:
        yield Env(app, http, uc, gl, hosts, admin, zhou, zhao, chen, sun, wang, bot)
