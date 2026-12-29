from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx
import mock_pg
import pytest
from argon2 import PasswordHasher
from atlas_base import AppError
from atlas_opsapi import OpsGuard
from atlas_servicekit import ErrorCatalog, install
from fastapi import FastAPI, HTTPException, Request

KEYS = {"usercenter": "key-uc", "alpha": "key-alpha", "beta": "key-beta", "opscenter": "key-ops"}
MODULES = {"usercenter": "OpsUserCenter", "alpha": "OpsAlpha", "beta": "OpsBeta"}
ALL_MODULES = ("OpsTenant", *MODULES.values())


def _forget() -> None:
    from atlas_opscenter.db import session as ops_db
    from atlas_opscenter.settings import get_settings as ops_settings
    from atlas_usercenter.db import session as uc_db
    from atlas_usercenter.settings import get_settings as uc_settings

    for cached in (
        ops_settings,
        ops_db.get_engine,
        ops_db.get_sessionmaker,
        uc_settings,
        uc_db.get_engine,
        uc_db.get_sessionmaker,
    ):
        cached.cache_clear()


@pytest.fixture(autouse=True)
async def _clean(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    from atlas_opscenter.db.session import get_engine as ops_engine
    from atlas_usercenter import security
    from atlas_usercenter.db.session import get_engine as uc_engine
    from atlas_usercenter.db.session import get_sessionmaker as uc_sessions
    from atlas_usercenter.kernel.audit import Actor
    from atlas_usercenter.provisioning.service import TenantProvisioning
    from atlas_usercenter.provisioning.spec import AdminSpec
    from atlas_usercenter.settings import get_settings as uc_settings

    monkeypatch.setenv("ATLAS_OPS_DATABASE_URL", mock_pg.URL)
    monkeypatch.setenv("ATLAS_UC_DATABASE_URL", mock_pg.URL)
    monkeypatch.setenv("ATLAS_UC_OPS_API_KEY", KEYS["usercenter"])
    monkeypatch.setattr(
        security, "_hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
    )
    _forget()
    mock_pg.reset()
    async with uc_sessions()() as s:
        await TenantProvisioning(s, Actor.system(), uc_settings()).open_first(
            "星海科技", AdminSpec(account="admin", name="管理员", email="a@x.com")
        )
        await s.commit()
    yield
    await ops_engine().dispose()
    await uc_engine().dispose()
    _forget()


class Down(AppError):
    status_code = 503
    public = True

    def __init__(self, system: str) -> None:
        super().__init__("DOWN", f"{system} 暂时不可用")


@dataclass
class FakeSystem:
    code: str
    calls: list[tuple[str, str]] = field(default_factory=list)
    fail: dict[str, int] = field(default_factory=dict)
    reject: set[str] = field(default_factory=set)
    purge_batches: int = 1
    purge_takes_s: float = 0.0
    created: dict[str, dict[str, Any]] = field(default_factory=dict)
    quotas: dict[str, dict[str, Any]] = field(default_factory=dict)
    idempotency: list[str | None] = field(default_factory=list)
    setup_items: list[dict[str, Any]] = field(default_factory=list)
    setup_done: dict[str, set[str]] = field(default_factory=dict)

    def app(self) -> FastAPI:
        app = FastAPI()
        guard = OpsGuard(KEYS[self.code])

        def _check(action: str) -> None:
            if action in self.reject:
                raise HTTPException(409, f"{self.code} 不同意 {action}")
            if self.fail.get(action, 0) > 0:
                self.fail[action] -= 1
                raise Down(self.code)

        async def _called(action: str, tenant: UUID, request: Request) -> None:
            stamp = await guard.verify(request)
            self.calls.append((action, str(tenant)))
            self.idempotency.append(str(stamp.idempotency_key) if stamp.idempotency_key else None)
            _check(action)

        @app.put("/ops/v1/tenants/{tenant}")
        async def create(tenant: UUID, request: Request) -> dict[str, Any]:
            await _called("create", tenant, request)
            body = await request.json()
            self.created[str(tenant)] = body
            switches = body.get("setup") or {}
            done = self.setup_done.setdefault(str(tenant), set())
            outcomes = []
            for item in self.setup_items:
                if not switches.get(item["code"], item.get("default_on", True)):
                    continue
                status = "ALREADY" if item["code"] in done else "DONE"
                done.add(item["code"])
                outcomes.append(
                    {
                        "item": item["code"],
                        "status": status,
                        "note": "好了",
                        "translations": {"en-US": {"note": "All set"}},
                    }
                )
            return {"tenant_uuid": str(tenant), "setup": outcomes}

        @app.get("/ops/v1/tenant-setup")
        async def setup_items(request: Request) -> list[dict[str, Any]]:
            await guard.verify(request)
            return [{"description": "", **i} for i in self.setup_items]

        @app.delete("/ops/v1/tenants/{tenant}")
        async def delete(tenant: UUID, request: Request) -> dict[str, Any]:
            await _called("delete", tenant, request)
            await asyncio.sleep(self.purge_takes_s)
            left = sum(1 for a, _ in self.calls if a == "delete") < self.purge_batches
            return {"deleted": {"rows": 10}, "remaining": left}

        @app.put("/ops/v1/quotas/{tenant}")
        async def set_quota(tenant: UUID, request: Request) -> dict[str, Any]:
            await guard.verify(request)
            self.quotas[str(tenant)] = await request.json()
            return {"tenant_uuid": str(tenant)}

        @app.get("/ops/v1/capacity")
        async def capacity(request: Request) -> dict[str, Any]:
            await guard.verify(request)
            return {"usage": {"storage_bytes": 1}}

        @app.get("/ops/v1/echo/{rest:path}")
        async def echo(rest: str, request: Request) -> dict[str, Any]:
            """验签名后回显路径：签名两边的路径编码要对得上（中文、空格）。"""
            await guard.verify(request)
            return {"rest": rest, "query": dict(request.query_params)}

        install(app, catalog=ErrorCatalog({"DOWN": (503, "暂时不可用")}))
        return app


class Router(httpx.AsyncBaseTransport):
    def __init__(self, apps: dict[str, Any]) -> None:
        self._t = {host: httpx.ASGITransport(app=app) for host, app in apps.items()}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        return await self._t[request.url.host].handle_async_request(request)


@dataclass
class World:
    ops: Any
    alpha: FakeSystem
    beta: FakeSystem
    sweeper: Any


@pytest.fixture
async def world() -> AsyncIterator[World]:
    from atlas_opscenter.api.app import create_app
    from atlas_opscenter.db.session import get_sessionmaker
    from atlas_opscenter.gateway import Capability, SystemEntry, SystemRegistry
    from atlas_opscenter.settings import OpsSettings
    from atlas_opscenter.tenants import OperationSweeper, StepRunner
    from atlas_usercenter.api.app import create_app as uc_app

    alpha, beta = FakeSystem("alpha"), FakeSystem("beta")
    settings = OpsSettings(database_url=mock_pg.URL, system_keys=KEYS, cors_origins=[])

    def entry(code: str, name: str, host: str, *caps: Capability) -> SystemEntry:
        return SystemEntry(
            code, name, frozenset(caps), MODULES[code], address=lambda: f"http://{host}"
        )

    registry = SystemRegistry(
        [
            entry("usercenter", "用户中心", "uc", Capability.USER_CENTER),
            entry("alpha", "甲", "alpha", Capability.LIFECYCLE, Capability.CAPACITY),
            entry("beta", "乙", "beta", Capability.LIFECYCLE),
        ]
    )
    transport = Router({"uc": uc_app(), "alpha": alpha.app(), "beta": beta.app()})
    app = create_app(settings=settings, registry=registry, transport=transport, background=False)
    client = app.state.ops_client
    sweeper = OperationSweeper(get_sessionmaker(), StepRunner(client), settings.lease_s)
    yield World(app, alpha, beta, sweeper)
    await client.aclose()


class Console:
    def __init__(self, app: Any, user: UUID | None = None, tenant: UUID | None = None) -> None:
        headers = {"X-Caller-App": "gateway"}
        if user is not None and tenant is not None:
            headers |= {"X-Uid": str(user), "X-Tenant-Id": str(tenant)}
        self.user, self.tenant = user, tenant
        self.http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://ops", headers=headers
        )

    async def close(self) -> None:
        await self.http.aclose()

    async def get(self, url: str, **kw: Any) -> httpx.Response:
        return await self.http.get(url, **kw)

    async def send(self, method: str, url: str, json: Any = None) -> httpx.Response:
        return await self.http.request(method, url, json=json)

    async def post(self, url: str, json: Any = None) -> httpx.Response:
        return await self.send("POST", url, json)


async def system_tenant() -> tuple[UUID, UUID]:
    from atlas_usercenter.db.models import Tenant, User
    from atlas_usercenter.db.session import get_sessionmaker as uc_sessions
    from atlas_usercenter.kernel.audit import Actor
    from atlas_usercenter.kernel.tenancy import platform_scope
    from atlas_usercenter.provisioning.service import TenantProvisioning
    from atlas_usercenter.provisioning.spec import AdminSpec
    from atlas_usercenter.settings import get_settings as uc_settings
    from sqlalchemy import select

    async with uc_sessions()() as s:
        with platform_scope(s):
            t = await s.scalar(select(Tenant).where(Tenant.is_system.is_(True)))
        if t is None:
            await TenantProvisioning(s, Actor.system(), uc_settings()).open_system(
                "platform", "平台运营", AdminSpec(account="ops", name="值班", email="o@p.com")
            )
            await s.commit()
            with platform_scope(s):
                t = await s.scalar(select(Tenant).where(Tenant.is_system.is_(True)))
        with platform_scope(s):
            admin = await s.scalar(select(User.uuid).where(User.uuid == t.admin_uuid))
        return t.uuid, admin


async def uc_user(tenant: UUID, account: str) -> UUID:
    from atlas_usercenter import assembly
    from atlas_usercenter.db.session import get_sessionmaker as uc_sessions
    from atlas_usercenter.kernel.audit import Actor
    from atlas_usercenter.kernel.tenancy import tenant_scope
    from atlas_usercenter.settings import get_settings as uc_settings

    async with uc_sessions()() as s:
        with tenant_scope(s, tenant):
            root = await assembly.org(s, Actor.system()).root()
            assert root is not None
            user, _temp = await assembly.persons(s, Actor.system(), uc_settings()).create(
                {
                    "name": account,
                    "account": account,
                    "email": f"{account}@p.com",
                    "dept_uuid": root.uuid,
                }
            )
            await s.commit()
            return user.uuid


async def grant(tenant: UUID, user: UUID, levels: dict[str, str], *, auditor: bool = False) -> None:
    from atlas_usercenter.db.models import DataType, DataTypeAcl, Grant, Role
    from atlas_usercenter.db.session import get_sessionmaker as uc_sessions
    from atlas_usercenter.kernel.tenancy import platform_scope, tenant_scope
    from sqlalchemy import select

    rank = {"READ": 1, "WRITE": 2, "OWNER": 3}
    async with uc_sessions()() as s:
        with platform_scope(s):
            types = {d.code: d.uuid for d in await s.scalars(select(DataType))}
            role = await s.scalar(select(Role.uuid).where(Role.code == "OPS_AUDITOR"))
        with tenant_scope(s, tenant):
            for code, level in levels.items():
                s.add(
                    DataTypeAcl(
                        data_type_uuid=types[code],
                        level=rank[level],
                        subject_type="user",
                        user_uuid=user,
                    )
                )
            if auditor:
                s.add(Grant(kind="role", role_uuid=role, subject_type="user", user_uuid=user))
            await s.commit()


async def operator(
    app: Any, levels: dict[str, str], *, account: str | None = None, auditor: bool = False
) -> Console:
    tenant, admin = await system_tenant()
    await app.state.catalog_sync.run()
    user = await uc_user(tenant, account) if account else admin
    await grant(tenant, user, levels, auditor=auditor)
    return Console(app, user, tenant)


async def admin_console(app: Any) -> Console:
    return await operator(app, dict.fromkeys(ALL_MODULES, "OWNER"), auditor=True)
