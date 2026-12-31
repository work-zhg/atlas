from __future__ import annotations

import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from atlas_kmsclient import KmsClient, LocalKms
from atlas_redis import RedisConfig, RedisRuntime
from fake_dw import FakeWarehouse, Table
from fake_prom import FakePrometheus
from fakes import TENANT, FakeUserCenter, Person
from fastapi import FastAPI
from view_lake import CALLS, PLATFORM, USAGE, Lake

TEST_DB = "atlas_report_test"
DW_DB = "atlas_report_dw_test"
TEST_URL = f"postgresql+asyncpg://unit-test.invalid/{TEST_DB}"
DW_URL = f"postgresql+asyncpg://unit-test.invalid/{DW_DB}"
REDIS_URL = "redis://unit-test.invalid:6379/13"
REDIS_SERVICE = "report-test"
OPS_KEY = "ops-test-key"
RO_PASSWORD = "ro-pass-1"
BEIJING = ZoneInfo("Asia/Shanghai")
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=BEIJING)

LOCAL_KMS = LocalKms()

HOSTS = {"dw.test": ["127.0.0.1"], "prom.test": ["127.0.0.1"], "svc.test": ["10.43.0.5"]}


async def resolver(host: str) -> list[str]:
    if host in HOSTS:
        return HOSTS[host]
    raise OSError(f"解析不了 {host}")


REGIONS = {"华东": 1.6, "华南": 1.2}
CHANNELS = {"直销": 1.0, "电商": 0.6}
DEPTS = {"研发中心": (320, 32000), "销售部": (210, 24000)}


def _months() -> list[date]:
    out = []
    for i in range(23):
        y, m = divmod(i, 12)
        out.append(date(2025 + y, m + 1, 1))
    return out


MONEY = "numeric(14,2)"


def _tables() -> dict[str, Table]:
    sales = Table(
        "销售月汇总（大区 × 渠道）",
        [
            ("stat_month", "date", "统计月份"),
            ("region", "character varying(16)", "大区"),
            ("channel", "character varying(16)", "渠道"),
            ("order_cnt", "integer", "订单数"),
            ("amount", MONEY, "销售额（元）"),
            ("cost", MONEY, "成本（元）"),
            ("gross_profit", MONEY, "毛利（元）"),
            ("discount_amt", MONEY, "折扣金额（元）"),
        ],
    )
    hr = Table(
        "人力成本月汇总",
        [
            ("stat_month", "date", "统计月份"),
            ("dept", "character varying(16)", "部门"),
            ("headcount", "integer", "期末人数"),
            ("labor_cost", MONEY, "人力成本（元）"),
        ],
    )
    production = Table(
        "生产日汇总",
        [
            ("prod_date", "date", "生产日期"),
            ("plant", "character varying(16)", "工厂"),
            ("output_qty", "integer", "产量"),
            ("defect_qty", "integer", "不良数"),
        ],
    )
    lead = Table(
        "",
        [
            ("stat_month", "date", ""),
            ("stage", "character varying(16)", "阶段"),
            ("stage_no", "integer", "阶段序号"),
            ("lead_cnt", "integer", "数量"),
        ],
    )

    def add(table: Table, *values: Any) -> None:
        row = zip(table.columns, values, strict=True)
        table.rows.append({c[0]: Decimal(str(v)) if c[1] == MONEY else v for c, v in row})

    for i, m in enumerate(_months()):
        for r, rw in REGIONS.items():
            for c, cw in CHANNELS.items():
                orders = int(100 * rw * cw) + i
                amount = round(orders * 1000.0, 2)
                cost = round(amount * 0.7, 2)
                add(sales, m, r, c, orders, amount, cost, round(amount - cost, 2), "10.00")
        for d, (hc, avg) in DEPTS.items():
            add(hr, m, d, hc + i, (hc + i) * avg)
        for no, (stage, base) in enumerate((("线索", 1000), ("商机", 400), ("签约", 120)), 1):
            add(lead, m, stage, no, base + i)
    for day in range(30):
        on = date.fromordinal(date(2026, 11, 10).toordinal() + day)
        for plant, base in (("苏州工厂", 1200), ("成都工厂", 700)):
            add(production, on, plant, base + day, day % 7)
    return {
        "dws_sales_m": sales,
        "dws_hr_cost_m": hr,
        "dws_production_d": production,
        "ads_lead_funnel_m": lead,
    }


@pytest.fixture(autouse=True)
def dw(monkeypatch: pytest.MonkeyPatch) -> FakeWarehouse:
    from atlas_report.connections.dialects import postgres

    fake = FakeWarehouse(DW_DB, {"report_ro": (RO_PASSWORD, False), "atlas": ("atlas", True)})
    fake.tables = _tables()
    monkeypatch.setattr(postgres.asyncpg, "connect", fake.connect)
    monkeypatch.setattr(postgres.asyncpg, "create_pool", fake.create_pool)
    return fake


@pytest.fixture(autouse=True)
def prom(monkeypatch: pytest.MonkeyPatch) -> FakePrometheus:
    from atlas_report.connections.dialects import prometheus

    fake = FakePrometheus()
    monkeypatch.setattr(prometheus, "pinned_transport", fake.transport)
    return fake


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    overrides = {
        "ATLAS_REPORT_DATABASE_URL": TEST_URL,
        "ATLAS_REPORT_REDIS_URL": REDIS_URL,
        "ATLAS_REPORT_REDIS_SERVICE": REDIS_SERVICE,
        "ATLAS_REPORT_OPS_API_KEY": OPS_KEY,
        "ATLAS_REPORT_CORS_ORIGINS": "[]",
    }
    saved = {k: os.environ.get(k) for k in overrides}
    os.environ.update(overrides)

    from atlas_report.settings import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    settings.uc_base_url = "http://uc"
    settings.kms_url = "http://kms.invalid"
    settings.views_host = "lake.invalid"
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
    from atlas_report.db.session import get_engine, get_sessionmaker
    from atlas_report.settings import get_settings

    assert get_settings().database_url.endswith("/" + TEST_DB)
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    yield
    await get_engine().dispose()


def _params() -> Any:
    from atlas_report.params import Params

    return Params(
        denied_networks=("0.0.0.0/8", "169.254.0.0/16", "10.42.0.0/16", "10.43.0.0/16"),
        slot_wait_s=1,
    )


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now

    def at(self, text: str) -> None:
        self.now = datetime.fromisoformat(text).replace(tzinfo=BEIJING)


def sql_of(table: str) -> str:
    columns = [c for c, _, _ in _tables()[table].columns]
    return f"SELECT {', '.join(columns)}\nFROM {table}"


@dataclass
class Env:
    app: FastAPI
    http: httpx.AsyncClient
    uc: FakeUserCenter
    lake: Lake
    metrics: FakePrometheus
    clock: Clock
    lina: Person
    wang: Person
    zhang: Person

    @staticmethod
    def as_(p: Person) -> dict[str, str]:
        return {"X-Uid": p.uid, "X-Tenant-Id": str(p.tenant)}

    @property
    def rp(self) -> Any:
        return self.app.state.report

    async def call(
        self, who: Person, method: str, path: str, body: Any = None, *, status: int = 200, **q: Any
    ) -> Any:
        r = await self.http.request(
            method, f"/v1{path}", json=body, params=q, headers=self.as_(who)
        )
        assert r.status_code == status, (method, path, r.status_code, r.text)
        return r.json() if r.content else None

    async def add_dw(self, person: Person | None = None, **over: Any) -> dict[str, Any]:
        body = {
            "name": "经营数据源",
            "kind": "postgresql",
            "host": "dw.test",
            "port": 5432,
            "database": DW_DB,
            "schema": "publish",
            "account": "report_ro",
            "password": RO_PASSWORD,
            **over,
        }
        made = await self.call(person or self.lina, "POST", "/connections", body, status=201)
        return made["connection"]

    @staticmethod
    def own(conn: str, table: str = "dws_sales_m", **over: Any) -> dict[str, Any]:
        columns = [(c, kind, about.split("（")[0]) for c, kind, about in _tables()[table].columns]
        return {
            "name": table,
            "visibility": "private",
            "origin": "own",
            "conn_uuid": conn,
            "query": sql_of(table),
            "fields": [{"code": c, "label": title} for c, _, title in columns],
            "metrics": [
                {"name": title, "expr": f"SUM([{title}])"}
                for _, kind, title in columns
                if kind.startswith(("integer", "numeric"))
            ],
            **over,
        }

    async def add_dataset(
        self, conn: str, table: str = "dws_sales_m", person: Person | None = None, **over: Any
    ) -> dict[str, Any]:
        body = self.own(conn, table, **over)
        return await self.call(person or self.lina, "POST", "/datasets", body, status=201)

    async def change(self, ds: dict[str, Any], person: Person, **over: Any) -> dict[str, Any]:
        wanted = {
            "metrics": ("metric_uuid", "name", "expr", "unit", "rollup"),
            "fields": ("code", "label"),
        }
        keep = ("name", "visibility", "origin", "conn_uuid", "query", "version")
        body = {k: ds[k] for k in keep}
        body |= {k: [{x: one[x] for x in names} for one in ds[k]] for k, names in wanted.items()}
        return await self.call(person, "PUT", f"/datasets/{ds['dataset_uuid']}", {**body, **over})

    async def ask(self, who: Person, ds: dict[str, Any], *metrics: str, **more: Any) -> Any:
        chosen = [self.metric(ds, name) for name in metrics]
        query = {"dataset": ds["dataset_uuid"], "metrics": chosen, **more}
        return await self.call(who, "POST", "/query", {"query": query})

    @staticmethod
    def metric(ds: dict[str, Any], name: str) -> str:
        return next(m["metric_uuid"] for m in ds["metrics"] if m["name"] == name)


def make_app(uc: FakeUserCenter, lake: Lake, metrics: FakePrometheus, clock: Clock) -> FastAPI:
    from atlas_report.api.app import create_app
    from atlas_report.connections import PromSession
    from atlas_report.settings import get_settings
    from atlas_report.wiring import Outside

    rt = RedisRuntime(RedisConfig(url=REDIS_URL, service=REDIS_SERVICE))
    platform = httpx.AsyncClient(
        transport=metrics.transport(""), base_url="http://platform.invalid"
    )
    app = create_app(
        settings=get_settings(),
        outside=Outside(
            uc_transport=httpx.ASGITransport(app=uc.app()),
            kms=KmsClient(LOCAL_KMS),
            redis=rt.commands,
            resolver=resolver,
            lake=lake,
            prometheus=PromSession(platform),
            now=clock,
        ),
        params=_params(),
    )
    app.state.report.redis_rt = rt
    return app


@pytest.fixture
async def env() -> AsyncIterator[Env]:
    uc, lake, metrics, clock = FakeUserCenter(), Lake(), FakePrometheus(), Clock()
    lina = uc.add("李娜", "lina", manager=True, uid="00000000-0000-7000-8000-0000000000a1")
    wang = uc.add("王磊", "wang", uid="00000000-0000-7000-8000-0000000000b2")
    zhang = uc.add("张伟", "zhang", manager=True, uid="00000000-0000-7000-8000-0000000000c3")
    app = make_app(uc, lake, metrics, clock)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://report"
    ) as http:
        try:
            yield Env(app, http, uc, lake, metrics, clock, lina, wang, zhang)
        finally:
            await app.state.report.aclose()


@pytest.fixture
def chen(env: Env) -> Person:
    views = dict.fromkeys((USAGE, CALLS, "dws_tenant_usage_day"), "READ")
    return env.uc.add("陈默", "chen", tenant=PLATFORM, manager=True, platform=True, views=views)


__all__ = ["TENANT", "Env"]
