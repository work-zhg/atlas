"""KMS 测试夹具。

★ 独立的测试库 atlas_kms_test（不碰开发库），每个用例前清空。
★ 根密钥用内存里的（StaticRootKeyring），不读文件。
★ 用户中心是假的（进程内 ASGI）：按开放接口的契约回答授权快照、「密钥」数据权限，
  记下登记的数据对象。
★ 定时任务不起（background=False）：测试里直接调 job.run()。
"""

from __future__ import annotations

import asyncio
import base64
import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

KMS_DB = "atlas_kms_test"
_ADMIN_URL = "postgresql+asyncpg://atlas:atlas@localhost:5433/postgres"
KMS_URL = f"postgresql+asyncpg://atlas:atlas@localhost:5433/{KMS_DB}"

SYSTEM_TENANT = UUID("00000000-0000-0000-0000-00000000a001")
OTHER_TENANT = UUID("00000000-0000-0000-0000-00000000b002")


def root_line(root_id: str, seed: int) -> str:
    return f"{root_id}={base64.b64encode(bytes([seed]) * 32).decode()}"


R1 = root_line("r1", 1)
R2 = root_line("r2", 2)


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    saved = os.environ.get("ATLAS_KMS_DATABASE_URL")
    os.environ["ATLAS_KMS_DATABASE_URL"] = KMS_URL

    async def _ensure() -> None:
        engine = create_async_engine(_ADMIN_URL, isolation_level="AUTOCOMMIT")
        async with engine.connect() as conn:
            if not await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": KMS_DB}
            ):
                await conn.execute(text(f"CREATE DATABASE {KMS_DB}"))
        await engine.dispose()

    asyncio.run(_ensure())
    from atlas_kms.__main__ import migrate
    from atlas_kms.settings import get_settings

    get_settings.cache_clear()
    migrate()
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("ATLAS_KMS_DATABASE_URL", None)
        else:
            os.environ["ATLAS_KMS_DATABASE_URL"] = saved
        get_settings.cache_clear()


@pytest.fixture(autouse=True)
async def _clean() -> AsyncIterator[None]:
    from atlas_kms.db.models import Base
    from atlas_kms.db.session import get_engine, get_sessionmaker
    from atlas_kms.settings import get_settings

    assert get_settings().database_url.endswith("/" + KMS_DB)
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    async with get_sessionmaker()() as s:
        await s.execute(text(f"TRUNCATE {', '.join(t.name for t in Base.metadata.sorted_tables)}"))
        await s.commit()
    yield
    await get_engine().dispose()


# ───────────────────────────── 假用户中心


@dataclass
class Person:
    uid: UUID
    name: str
    tenant: UUID = SYSTEM_TENANT
    #: 「全部密钥」的级别
    key_all: str = "NONE"
    #: 单把密钥的级别
    keys: dict[str, str] = field(default_factory=dict)
    ops: set[str] = field(default_factory=set)


@dataclass
class FakeUserCenter:
    people: dict[UUID, Person] = field(default_factory=dict)
    #: 登记过的数据对象：data_id → (data_name, Owner 的 uid)
    registered: dict[str, tuple[str, str]] = field(default_factory=dict)
    calls: list[tuple[str, str, dict[str, str]]] = field(default_factory=list)
    fail_register: bool = False

    def add(self, name: str, **kw: Any) -> Person:
        p = Person(uuid4(), name, **kw)
        self.people[p.uid] = p
        return p

    def app(self) -> FastAPI:
        app = FastAPI()

        def _who(request: Request) -> None:
            self.calls.append((request.method, request.url.path, dict(request.headers)))
            assert request.headers["x-caller-app"] == "kms"

        @app.get("/open/v1/users/{uid}/authz")
        async def authz(uid: UUID, request: Request) -> Any:
            _who(request)
            p = self.people.get(uid)
            if p is None:
                return JSONResponse({"code": "USER_NOT_FOUND"}, status_code=404)
            # kms 是「仅系统租户」的应用：别的租户的人 can_access 为假
            system = p.tenant == SYSTEM_TENANT
            return {
                "user": {
                    "id": str(uid),
                    "name": p.name,
                    "account": p.name.lower(),
                    "tenant_id": str(p.tenant),
                },
                "can_access": system,
                "permissions": sorted(p.ops) if system else [],
                "roles": [],
                "menus": [],
            }

        @app.post("/open/v1/data-permissions/accessible/batch")
        async def accessible(request: Request) -> Any:
            _who(request)
            body = await request.json()
            assert body["data_codes"] == ["KmsKey"]
            people = [self.people[UUID(u)] for u in body["user_ids"]]
            return {
                "users": {
                    str(p.uid): {"KmsKey": {"items": p.keys, "type_permission": p.key_all}}
                    for p in people
                }
            }

        @app.post("/open/v1/data-permissions/objects/batch")
        async def batch(request: Request) -> Any:
            _who(request)
            if self.fail_register:
                return JSONResponse({"code": "X", "message": "坏了"}, status_code=422)
            [obj] = (await request.json())["objects"]
            owner = obj["grants"][0]["subject_id"]
            assert obj["grants"][0]["permission"] == "OWNER"
            self.registered[obj["data_id"]] = (obj["data_name"], owner)
            self.people[UUID(owner)].keys[obj["data_id"]] = "OWNER"
            return {}

        return app


@pytest.fixture
def uc() -> FakeUserCenter:
    return FakeUserCenter()


@dataclass
class Env:
    app: FastAPI
    http: httpx.AsyncClient
    uc: FakeUserCenter
    owner: Person
    writer: Person
    reader: Person
    auditor: Person

    @staticmethod
    def as_(p: Person) -> dict[str, str]:
        return {"X-Uid": str(p.uid), "X-Tenant-Id": str(p.tenant), "X-Caller-App": "gateway"}

    @staticmethod
    def caller(code: str, **extra: str) -> dict[str, str]:
        return {"X-Caller-App": code, **extra}

    async def create_key(
        self, code: str, callers: dict[str, list[str]], *, by: Person | None = None
    ) -> dict[str, Any]:
        r = await self.http.post(
            "/v1/keys",
            json={"code": code, "purpose": f"{code} 的用途", "callers": callers},
            headers=self.as_(by or self.owner),
        )
        assert r.status_code == 201, r.text
        return r.json()

    async def encrypt(self, caller: str, code: str, plain: bytes | str) -> httpx.Response:
        raw = plain.encode() if isinstance(plain, str) else plain
        return await self.http.post(
            "/v1/encrypt",
            json={"key": code, "plaintext": base64.b64encode(raw).decode()},
            headers=self.caller(caller),
        )

    async def decrypt(self, caller: str, ct: str, **extra: str) -> httpx.Response:
        return await self.http.post(
            "/v1/decrypt", json={"ciphertext": ct}, headers=self.caller(caller, **extra)
        )

    async def rewrap(self, caller: str, ct: str) -> httpx.Response:
        return await self.http.post(
            "/v1/rewrap", json={"ciphertext": ct}, headers=self.caller(caller)
        )


def make_app(uc: FakeUserCenter, roots: str = R1) -> FastAPI:
    from atlas_kms.api.app import create_app
    from atlas_kms.material import StaticRootKeyring
    from atlas_kms.settings import get_settings

    return create_app(
        settings=get_settings(),
        keyring=StaticRootKeyring(roots),
        uc_transport=httpx.ASGITransport(app=uc.app()),
        background=False,
    )


def client_of(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://kms")


@pytest.fixture
async def env(uc: FakeUserCenter) -> AsyncIterator[Env]:
    app = make_app(uc)
    async with client_of(app) as http:
        yield Env(
            app=app,
            http=http,
            uc=uc,
            owner=uc.add("周岚", key_all="OWNER", ops={"kms:audit"}),
            writer=uc.add("刘洋", key_all="WRITE"),
            reader=uc.add("陈默", key_all="READ"),
            auditor=uc.add("审计员", ops={"kms:audit"}),
        )
