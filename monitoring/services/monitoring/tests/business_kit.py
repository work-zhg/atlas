from __future__ import annotations

import json
import sqlite3
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import sqlglot
from atlas_jobs import NoParams
from atlas_kmsclient import KmsClient
from atlas_monitoring.api.app import create_app
from atlas_monitoring.business import Business
from atlas_monitoring.business.query import Statement
from atlas_monitoring.business.warehouse import Login, Unreadable, Why
from atlas_monitoring.notify import BotSender, MessengerService
from atlas_monitoring.settings import MonitoringSettings
from atlas_opsapi import OperatorStamp, sign
from conftest import OPS_KEY
from fakes import BEIJING, Clock, World
from pydantic import SecretStr

PROVIDER, PROVIDER_KEY = "dataplatform", "demo_provider_key"
PAGE = "https://atlas.example.com/monitoring-ui"

COLUMNS = {
    "model": "model",
    "dept": "dept_uuid",
    "user": "user_uuid",
    "agent": "agent_uuid",
}
NAMES = {"dept": "dept_name", "user": "user_name", "agent": "agent_name"}
ALL = (
    "cost_alert:view",
    "cost_alert:manage",
    "calls_alert:view",
    "calls_alert:manage",
    "alert_channel:manage",
)

CATALOG: dict[str, Any] = {
    "timezone": "Asia/Shanghai",
    "categories": [
        {"key": "cost", "title": {"zh-CN": "费用", "en-US": "Cost"}},
        {"key": "calls", "title": {"zh-CN": "调用", "en-US": "Calls"}},
    ],
    "tables": [
        {
            "table": "dws_model_usage_day",
            "deadline": "07:00",
            "metrics": [
                {
                    "key": "model_cost",
                    "category": "cost",
                    "title": {"zh-CN": "模型费用", "en-US": "Model cost"},
                    "unit": {"zh-CN": "元", "en-US": "CNY"},
                    "digits": 2,
                    "add": ["cost"],
                    "gap": {
                        "dimension": "model",
                        "happened": ["call_count"],
                        "note": {"zh-CN": "未设置单价，费用按 0 计算"},
                        "link_text": {"zh-CN": "设置单价"},
                        "link": "/models",
                    },
                },
                {
                    "key": "model_calls",
                    "category": "calls",
                    "title": {"zh-CN": "调用次数", "en-US": "Calls"},
                    "unit": {"zh-CN": "次", "en-US": "calls"},
                    "add": ["call_count"],
                },
                {
                    "key": "model_failures",
                    "category": "calls",
                    "title": {"zh-CN": "失败率", "en-US": "Failure rate"},
                    "unit": {"zh-CN": "%", "en-US": "%"},
                    "digits": 1,
                    "add": ["call_count"],
                    "subtract": ["success_count"],
                    "per": ["call_count"],
                    "times": "100",
                },
            ],
            "dimensions": [
                {"key": "model", "title": {"zh-CN": "模型"}, "id": "model", "name": "model"},
                {
                    "key": "dept",
                    "title": {"zh-CN": "部门", "en-US": "department"},
                    "id": "dept_uuid",
                    "name": "dept_name",
                },
                {
                    "key": "user",
                    "title": {"zh-CN": "人员"},
                    "id": "user_uuid",
                    "name": "user_name",
                },
            ],
        }
    ],
}


class FakeStarRocks:
    def __init__(self) -> None:
        self.databases: dict[str, sqlite3.Connection] = {}
        self.accounts: dict[str, tuple[str, str]] = {}
        self.down: Why | None = None
        self.ran: list[tuple[str, str]] = []

    def add(self, database: str, account: str, password: str) -> None:
        self.accounts[account] = (database, password)
        db = self.databases.setdefault(database, sqlite3.connect(":memory:"))
        db.create_function("CONCAT", 2, lambda a, b: f"{a}{b}")
        db.create_function("LOCATE", 2, lambda part, text: str(text).find(str(part)) + 1)
        db.executescript("""
            CREATE TABLE dws_model_usage_day (
              biz_date TEXT, model TEXT, dept_uuid TEXT, dept_name TEXT, user_uuid TEXT,
              user_name TEXT, call_count INTEGER, success_count INTEGER, cost NUMERIC);
            CREATE TABLE data_freshness (
              table_name TEXT, table_title TEXT, biz_date TEXT, released_at TEXT);
        """)

    def use(self, database: str, day: date, **row: Any) -> None:
        full = {
            "model": "deepseek-v4",
            "dept_uuid": "d-1",
            "dept_name": "研发部",
            "user_uuid": "u-1",
            "user_name": "沈安",
            "call_count": 100,
            "cost": 0,
            **row,
            "biz_date": day.isoformat(),
        }
        full.setdefault("success_count", full["call_count"])
        names = ", ".join(full)
        marks = ", ".join("?" * len(full))
        self.databases[database].execute(
            f"INSERT INTO dws_model_usage_day ({names}) VALUES ({marks})", [*full.values()]
        )

    def release(self, day: date, *databases: str) -> None:
        for name in databases or self.databases:
            db = self.databases[name]
            db.execute("DELETE FROM data_freshness")
            db.execute(
                "INSERT INTO data_freshness VALUES ('dws_model_usage_day', '模型用量日汇总', ?, ?)",
                (day.isoformat(), f"{day + timedelta(days=1)} 03:12:00"),
            )

    @asynccontextmanager
    async def open(self, login: Login) -> AsyncIterator[_Reader]:
        if self.down is not None:
            raise Unreadable(self.down)
        if self.accounts.get(login.account) != (
            login.database,
            login.password.get_secret_value(),
        ):
            raise Unreadable(Why.DENIED)
        yield _Reader(self, login)


@dataclass
class _Reader:
    warehouse: FakeStarRocks
    login: Login

    async def rows(self, statement: Statement) -> list[tuple[Any, ...]]:
        if self.warehouse.down is not None:
            raise Unreadable(self.warehouse.down)
        sql = statement.sql.replace("%s", "?")
        sqlglot.parse_one(sql, read="starrocks")
        self.warehouse.ran.append((self.login.account, statement.sql))
        cursor = self.warehouse.databases[self.login.database].execute(sql, statement.params)
        rows = cursor.fetchmany(statement.limit)
        if "data_freshness" in sql:
            return [(name, date.fromisoformat(day), at) for name, day, at in rows]
        return rows


@dataclass
class Company:
    uuid: UUID
    name: str
    database: str
    account: str
    password: str
    people: dict[str, dict[str, Any]] = field(default_factory=dict)
    bots: dict[str, dict[str, Any]] = field(default_factory=dict)

    def person(self, name: str, *operations: str, locale: str = "zh-CN") -> str:
        uid = str(uuid4())
        self.people[uid] = {
            "id": uid,
            "name": name,
            "account": name,
            "status": "active",
            "locale": locale,
            "operations": operations,
        }
        return uid

    def bot(self, kind: str, name: str) -> UUID:
        bot = uuid4()
        self.bots[str(bot)] = {
            "id": str(bot),
            "name": name,
            "kind": kind,
            "channel_name": "钉钉",
            "status": "ready",
            "reason": None,
        }
        return bot


class Neighbours:
    def __init__(self) -> None:
        self.companies: dict[str, Company] = {}
        self.notices: dict[str, tuple[Company, dict[str, Any]]] = {}
        self.failing: dict[str, str] = {}

    def company(self, request: httpx.Request) -> Company:
        return self.companies[request.headers["x-tenant-id"]]

    def usercenter(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/open/v1")
        if path == "/tenants":
            rows = [
                {"id": str(c.uuid), "name": c.name, "is_system": i == 0}
                for i, c in enumerate(self.companies.values())
            ]
            return httpx.Response(200, json=rows)
        company = self.company(request)
        if path.endswith("/authz"):
            person = company.people.get(path.split("/")[2])
            if person is None:
                return httpx.Response(404, json={"code": "USER_NOT_FOUND", "message": "没有"})
            user = {**person, "tenant_id": str(company.uuid)}
            granted = {"permissions": person["operations"], "can_access": True}
            return httpx.Response(200, json={"user": user, **granted})
        if path == "/users/batch":
            ids = json.loads(request.content)["ids"]
            return httpx.Response(200, json=[company.people[i] for i in ids if i in company.people])
        found = [p for p in company.people.values() if request.url.params["q"] in p["name"]]
        return httpx.Response(200, json={"items": found, "total": len(found)})

    def message(self, request: httpx.Request) -> httpx.Response:
        company = self.company(request)
        body = json.loads(request.content) if request.content else {}
        match request.method, request.url.path.removeprefix("/v1"):
            case "GET", "/bots/selectable":
                query = request.url.params
                rows = [b for b in company.bots.values() if b["kind"] == query["kind"]]
                return httpx.Response(200, json={"items": rows, "total": len(rows)})
            case "POST", "/bots/batch":
                rows = [company.bots[i] for i in body["ids"] if i in company.bots]
                return httpx.Response(200, json=rows)
            case "POST", "/notices":
                for n in body["notices"]:
                    if n["bot_id"] not in company.bots:
                        return httpx.Response(404, json={"code": "X", "message": "机器人不存在"})
                    self.notices.setdefault(n["id"], (company, n))
                return httpx.Response(202, json={"accepted": 1})
            case "POST", "/notices/batch":
                return httpx.Response(200, json=[self._result(i) for i in body["ids"]])
        raise AssertionError(f"没想到会调 {request.method} {request.url.path}")

    def _result(self, notice: str) -> dict[str, Any]:
        company, sent = self.notices[notice]
        why = self.failing.get(company.bots[sent["bot_id"]]["name"])
        status = {"status": "failed" if why else "sent", "reason": why}
        people = [{"uid": uid, **status} for uid in sent["to"]]
        return {"id": notice, **status, "people": people}

    def told(self, company: Company) -> list[dict[str, Any]]:
        return [n for owner, n in self.notices.values() if owner is company]


class Person:
    def __init__(self, city: City, company: Company, uid: str) -> None:
        self.city = city
        self.company = company
        self.uid = uid
        self.locale = "zh-CN"

    async def __call__(
        self, method: str, path: str, body: Any = None, *, status: int | None = None, **query: Any
    ) -> Any:
        r = await self.city.http.request(
            method,
            f"/v1{path}",
            json=body,
            params=query,
            headers={
                "X-Tenant-Id": str(self.company.uuid),
                "X-Uid": self.uid,
                "Accept-Language": self.locale,
            },
        )
        wanted = (status,) if status is not None else (200, 201, 204)
        assert r.status_code in wanted, (method, path, r.status_code, r.text)
        return r.json() if r.content else None

    async def channel(self, name: str = "财务群", *people: str) -> str:
        kind = "person" if people else "bot"
        bot = self.company.bot("app" if people else "group", name)
        body = {"name": name, "kind": kind, "bot_uuid": str(bot), "people": list(people)}
        return (await self("POST", "/channels", body))["channel_uuid"]

    async def publish(self, **changes: Any) -> str:
        body = {"definition": rule(**changes), "publish": True}
        return (await self("POST", "/rules", body))["rule_uuid"]

    async def firing(self) -> list[dict[str, Any]]:
        return (await self("GET", "/alerts"))["data"]

    async def ended(self) -> list[dict[str, Any]]:
        return (await self("GET", "/alerts", ended=True))["data"]


def level(value: float | None, *channels: str, level: str = "warning", op: str = "above") -> Any:
    return {"level": level, "op": op, "value": value, "channels": list(channels)}


def rule(**changes: Any) -> dict[str, Any]:
    return {"name": "本月模型费用超限", "metric": "model_cost", "span": "month", **changes}


def beijing(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=BEIJING)


class City:
    def __init__(self, world: World, warehouse: FakeStarRocks, around: Neighbours) -> None:
        self.world = world
        self.warehouse = warehouse
        self.around = around
        self.clock: Clock = world.clock
        self.http: httpx.AsyncClient

    @property
    def business(self) -> Business:
        return self.world.m.business

    @classmethod
    async def build(cls, world: World) -> City:
        settings: MonitoringSettings = world.m.settings
        settings.provider_keys = {PROVIDER: SecretStr(PROVIDER_KEY)}
        settings.biz_page_url, settings.authz_ttl_s = PAGE, 0
        warehouse, around = FakeStarRocks(), Neighbours()
        kms: KmsClient = world.m.kms
        await world.m.business.aclose()
        world.m.business = Business.build(
            settings,
            sessions=world.m.sessions,
            kms=kms,
            messengers=MessengerService(
                settings,
                message_transport=httpx.MockTransport(around.message),
                uc_transport=httpx.MockTransport(around.usercenter),
            ),
            warehouse=warehouse,
            uc_transport=httpx.MockTransport(around.usercenter),
            bots=BotSender(ask_every_s=0),
            clock=world.clock,
        )
        city = cls(world, warehouse, around)
        city.clock.now = beijing("2026-12-24T03:10")
        app = create_app(settings=settings, monitoring=world.m)
        city.http = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        )
        await city.provide("PUT", f"/alert-catalogs/{PROVIDER}", CATALOG)
        return city

    async def provide(
        self,
        method: str,
        path: str,
        body: Any = None,
        *,
        key: str = PROVIDER_KEY,
        status: int | None = None,
    ) -> Any:
        raw = json.dumps(body, default=str).encode() if body is not None else b""
        full = f"/ops/v1{path}"
        headers = sign(key.encode(), method, full.split("?")[0], raw, stamp=OperatorStamp())
        r = await self.http.request(
            method, full, content=raw, headers={**headers, "Content-Type": "application/json"}
        )
        wanted = (status,) if status is not None else (200, 201, 204)
        assert r.status_code in wanted, (method, path, r.status_code, r.text)
        return r.json() if r.content else None

    async def ops(self, method: str, path: str, body: Any = None) -> Any:
        return await self.provide(method, path, body, key=OPS_KEY)

    async def company(self, name: str, until: str = "2026-12-22") -> Company:
        n = len(self.around.companies) + 1
        company = Company(uuid4(), name, f"t_{n}", f"alt_{n}", f"demo_password_{n}")
        self.around.companies[str(company.uuid)] = company
        self.warehouse.add(company.database, company.account, company.password)
        self.warehouse.release(date.fromisoformat(until), company.database)
        await self.register(company)
        return company

    async def register(self, company: Company, **changes: Any) -> Any:
        body = {
            "host": "starrocks.invalid",
            "port": 9030,
            "database": company.database,
            "account": company.account,
            "password": company.password,
        }
        path = f"/tenants/{company.uuid}/alert-sources/{PROVIDER}"
        return await self.provide("PUT", path, {**body, **changes})

    def person(
        self, company: Company, name: str, *operations: str, locale: str = "zh-CN"
    ) -> Person:
        who = Person(self, company, company.person(name, *operations, locale=locale))
        who.locale = locale
        return who

    async def morning(self, day: str, *databases: str) -> None:
        done = date.fromisoformat(day)
        self.warehouse.release(done, *databases)
        self.clock.now = beijing(f"{done + timedelta(days=1)}T03:12")
        await self.evaluate()
        await self.notify()

    async def nine(self) -> list[dict[str, Any]]:
        before = len(self.around.notices)
        self.clock.now = self.clock.now.astimezone(BEIJING).replace(hour=9, minute=0)
        await self.notify()
        return [n for _, n in [*self.around.notices.values()][before:]]

    async def evaluate(self) -> None:
        self.clock.forward(seconds=61)
        job, _ = self.business.jobs()
        await job.execute(None, NoParams())  # type: ignore[arg-type]

    async def notify(self) -> None:
        _, job = self.business.jobs()
        await job.execute(None, NoParams())  # type: ignore[arg-type]

    async def aclose(self) -> None:
        await self.http.aclose()


NOVEMBER = (
    104.42, 358.72, 365.07, 382.56, 358.5, 380.17, 83.04, 98.76, 382.67, 347.7,
    377.63, 284.05, 326.33, 90.88, 101.58, 338.78, 272.16, 296.35, 303.8, 379.46,
    109.57, 87.75, 365.3, 287.09, 343.95, 285.65, 270.81, 113.37, 89.54, 296.2,
)  # fmt: skip
DECEMBER = (
    432.46, 449.47, 507.19, 434.56, 130.37, 134.09, 390.05, 441.89, 460.57, 486.41,
    375.71, 120.8, 110.84, 489.05, 470.64, 367.43, 516.38, 513.62, 137.2, 135.41,
    385.75, 363.18, 444.5, 370.23, 390.93, 117.92, 108.01, 434.29, 430.58,
)  # fmt: skip


def two_months(warehouse: FakeStarRocks, database: str) -> None:
    months: Iterable[tuple[int, tuple[float, ...]]] = ((11, NOVEMBER), (12, DECEMBER))
    for month, costs in months:
        for i, cost in enumerate(costs):
            warehouse.use(database, date(2026, month, i + 1), cost=cost)
