from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
import mock_pg
import pytest
from atlas_base import utcnow
from atlas_kmsclient import KmsClient, LocalKms
from atlas_message.api.app import create_app
from atlas_message.channels import (
    DINGTALK_GROUP,
    FEISHU_GROUP,
    WECOM_GROUP,
    DingTalkAdapter,
    GroupWebhookAdapter,
    RawMessage,
)
from atlas_message.channels.dingtalk import _raw
from atlas_message.db.models import Base
from atlas_message.settings import MessageSettings, SystemEntry, get_settings
from atlas_message.wiring import Message
from atlas_servicekit import transaction
from atlas_tenancy import SystemReason, TenantScope
from fake_dingtalk import FakeDingTalk, said
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import SecretStr

DB = "atlas_message_test"
TENANT = UUID("00000000-0000-0000-0000-0000000e0001")
OTHER_TENANT = UUID("00000000-0000-0000-0000-0000000e0002")
OPS_KEY = "ops-test-key"
UID, OTHER_UID, ADMIN = (f"00000000-0000-0000-0000-0000000a000{n}" for n in (1, 2, 3))


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_MESSAGE_DATABASE_URL", f"postgresql+asyncpg://unit-test.invalid/{DB}")
    monkeypatch.setenv("ATLAS_MESSAGE_REDIS_URL", "redis://unit-test.invalid:6379/13")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@dataclass
class FakeSystem:
    got: list[tuple[dict[str, str], dict[str, Any]]] = field(default_factory=list)
    status: int = 200

    def app(self) -> FastAPI:
        api = FastAPI()

        @api.post("/inbound")
        async def inbound(request: Request) -> Response:
            self.got.append((dict(request.headers), await request.json()))
            return Response(status_code=self.status)

        return api

    def bodies(self, kind: str = "message") -> list[dict[str, Any]]:
        return [b for _, b in self.got if b["type"] == kind]


def _usercenter(phones: dict[str, str | None], locales: dict[str, str]) -> FastAPI:
    api = FastAPI()
    people = {UID: ("小明", []), OTHER_UID: ("小红", []), ADMIN: ("管理员", ["message:manage"])}

    @api.get("/open/v1/users/{uid}/authz")
    async def authz(uid: str) -> Any:
        if uid not in people:
            return JSONResponse({"message": "no user"}, status_code=404)
        name, permissions = people[uid]
        return {
            "user": {
                "id": uid,
                "account": uid[-4:],
                "name": name,
                "status": "active",
                "tenant_id": str(TENANT),
            },
            "can_access": True,
            "roles": [],
            "permissions": permissions,
        }

    def brief(uid: str) -> dict[str, Any]:
        return {
            "id": uid,
            "name": people[uid][0],
            "dept_id": "d1",
            "account": uid[-4:],
            "locale": locales.get(uid, "zh-CN"),
        }

    def busy() -> JSONResponse | None:
        return JSONResponse({"message": "忙"}, status_code=503) if "down" in phones else None

    @api.post("/open/v1/users/batch")
    async def batch(request: Request) -> Any:
        ids = (await request.json())["ids"]
        return busy() or [brief(i) for i in ids if i in people]

    @api.get("/open/v1/users")
    async def staff(q: str = "", page: int = 1, size: int = 50) -> Any:
        rows = [brief(u) for u in people if q in people[u][0]]
        return {"total": len(rows), "items": rows[(page - 1) * size : page * size]}

    @api.get("/open/v1/depts/tree")
    async def depts() -> Any:
        return [{"id": "d1", "parent_id": None, "name": "研发部", "leader_id": None}]

    @api.post("/open/v1/users/phones")
    async def numbers(request: Request) -> Any:
        assert request.headers["x-caller-app"] == "message"
        assert request.headers["x-tenant-id"] == str(TENANT)
        if "down" in phones:
            return JSONResponse({"message": "忙"}, status_code=503)
        ids = (await request.json())["ids"]
        return [{"id": i, "phone": phones[i]} for i in ids if i in phones]

    return api


@dataclass
class FakeGroup:
    got: list[httpx.Request] = field(default_factory=list)
    reply: httpx.Response = field(default_factory=lambda: httpx.Response(200, json={"errcode": 0}))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.got.append(request)
        return self.reply


@dataclass
class World:
    ms: Message
    ding: FakeDingTalk
    system: FakeSystem
    http: httpx.AsyncClient
    phones: dict[str, str | None]
    locales: dict[str, str]
    group: FakeGroup

    def as_system(self, tenant: UUID = TENANT, code: str = "crm") -> dict[str, str]:
        return {"X-Caller-App": code, "X-Tenant-Id": str(tenant), "X-Uid": UID}

    def as_person(self, uid: str = UID) -> dict[str, str]:
        return {
            "X-Caller-App": "gateway",
            "X-Tenant-Id": str(TENANT),
            "X-Uid": uid,
            "Accept-Language": self.locales.get(uid, "zh-CN"),
        }

    async def add_bot(
        self, app: str = "demo_app", options: dict[str, str] | None = None, code: str = "crm"
    ) -> str:
        credential = {"client_id": app, "client_secret": self.ding.apps[app]}
        r = await self.create_bot("dingtalk", credential, code=code, options=options or {})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    async def add_elsewhere(self, app: str = "demo_app") -> str:
        fields = {"client_id": app, "client_secret": self.ding.apps[app]}
        with TenantScope.enter(OTHER_TENANT):
            async with transaction(self.ms.sessions) as session:
                bot = await self.ms.bots(session).create(
                    "crm", channel="dingtalk", name="别家的", fields=fields, by=ADMIN
                )
                return str(bot.bot_uuid)

    async def create_bot(
        self,
        channel: str,
        credential: dict[str, str],
        *,
        code: str = "crm",
        uid: str = ADMIN,
        **more: Any,
    ) -> httpx.Response:
        body = {"system": code, "channel": channel, "name": "报销助手", "credential": credential}
        return await self.http.post("/v1/bots", headers=self.as_person(uid), json=body | more)

    async def hear(self, bot: str, text: str, **kw: Any) -> bool:
        raw: RawMessage = _raw(said(text, **kw))
        with TenantScope.enter(TENANT):
            async with transaction(self.ms.sessions) as session:
                return await self.ms.inbound(session).accept(UUID(bot), raw)

    async def settle(self) -> None:
        pumps = self.ms.pumps()
        while sum([await p.round() for p in pumps]):
            pass

    async def link(self, bot: str, uid: str = UID, **kw: Any) -> None:
        r = await self.http.post("/v1/me/accounts/dingtalk/code", headers=self.as_person(uid))
        await self.hear(bot, r.json()["code"], **kw)
        await self.settle()

    async def say(self, bot: str, text: str, **kw: Any) -> None:
        await self.hear(bot, text, **kw)
        await self.settle()

    def rows(self, table: str) -> list[dict[str, Any]]:
        return mock_pg.rows(Base.metadata.tables[table])

    async def shift(self, table: str, by: timedelta, *columns: str) -> None:
        t = Base.metadata.tables[table]
        with TenantScope.system(SystemReason.SWEEP):
            async with transaction(self.ms.sessions) as session:
                for row in self.rows(table):
                    await session.execute(
                        t.update()
                        .where(t.c.id == row["id"])
                        .values({c: row[c] - by for c in columns})
                    )

    async def due(self, table: str) -> None:
        t = Base.metadata.tables[table]
        with TenantScope.system(SystemReason.SWEEP):
            async with transaction(self.ms.sessions) as session:
                await session.execute(t.update().values(next_try_at=utcnow()))


@pytest.fixture
async def world() -> AsyncIterator[World]:
    ding, system = FakeDingTalk(), FakeSystem()
    phones: dict[str, str | None] = {}
    locales: dict[str, str] = {}
    group = FakeGroup()
    settings = MessageSettings(
        systems=[
            SystemEntry(
                code="crm",
                name="客户系统",
                translations={"en-US": "CRM"},
                receive_url="http://crm.test/inbound",
            ),
            SystemEntry(code="alerts", name="监控告警"),
            SystemEntry(code="hr", name="人事系统", receive_url="http://hr.test/inbound"),
        ],
        ops_api_key=SecretStr(OPS_KEY),
        accounts_url="https://atlas.example.com/message-ui/accounts",
    )
    ms = Message(
        settings,
        uc_transport=httpx.ASGITransport(app=_usercenter(phones, locales)),
        system_transport=httpx.ASGITransport(app=system.app()),
        kms=KmsClient(LocalKms()),
        adapters=[
            DingTalkAdapter(
                text_limit=lambda: settings.dingtalk_text_limit,
                transport=ding.transport(),
                connect=ding.connect,
            ),
            *(
                GroupWebhookAdapter(kind, transport=httpx.MockTransport(group))
                for kind in (DINGTALK_GROUP, WECOM_GROUP, FEISHU_GROUP)
            ),
        ],
    )
    app = create_app(settings=settings, message=ms)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://message.test"
    ) as http:
        yield World(ms, ding, system, http, phones, locales, group)
    await ms.aclose()
