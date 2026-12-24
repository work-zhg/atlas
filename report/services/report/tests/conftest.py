"""报表平台测试夹具。

★ 独立的测试库 atlas_report_test（元数据库，每个用例前清空）和 atlas_report_dw_test（当分析库用：
  publish 这个 Schema 里放几张汇总表，只读账号 report_ro）。不碰开发库。
★ Redis 用本机的（6380），键的服务段是 report-test，每个用例前清掉；不碰开发数据。
★ 用户中心是进程内的替身（fakes.py）；KMS 是客户端库的 LocalKms；地址解析是测试表：
  dw.test → 127.0.0.1（系统参数里放行本机），svc.test → 10.43.0.5（平台网段，拒绝）。
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx
import pytest
from atlas_kmsclient import KmsClient, LocalKms
from atlas_redis import RedisConfig, RedisRuntime
from fakes import TENANT, FakeUserCenter, Person
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

TEST_DB = "atlas_report_test"
DW_DB = "atlas_report_dw_test"
_ADMIN_URL = "postgresql+asyncpg://atlas:atlas@localhost:5433/postgres"
TEST_URL = f"postgresql+asyncpg://atlas:atlas@localhost:5433/{TEST_DB}"
DW_URL = f"postgresql+asyncpg://atlas:atlas@localhost:5433/{DW_DB}"
REDIS_URL = "redis://localhost:6380/13"
REDIS_SERVICE = "report-test"
OPS_KEY = "ops-test-key"
#: 数据平台登记连接用的那一把（和运营中心的不是同一把）
PROVIDER_KEY = "provider-test-key"
RO_PASSWORD = "ro-pass-1"
#: 演示数据的「今天」：今年 = 2026-01 ~ 2026-11
TODAY = date(2026, 12, 9)

LOCAL_KMS = LocalKms()

HOSTS = {"dw.test": ["127.0.0.1"], "svc.test": ["10.43.0.5"]}


async def resolver(host: str) -> list[str]:
    if host in HOSTS:
        return HOSTS[host]
    raise OSError(f"解析不了 {host}")


# ───────────────────────────── 分析库：几张汇总表

REGIONS = {"华东": 1.6, "华南": 1.2}
CHANNELS = {"直销": 1.0, "电商": 0.6}
DEPTS = {"研发中心": (320, 32000), "销售部": (210, 24000)}


def _months() -> list[date]:
    out = []
    for i in range(23):
        y, m = divmod(i, 12)
        out.append(date(2025 + y, m + 1, 1))
    return out


DW_SQL = [
    "DROP SCHEMA IF EXISTS publish CASCADE",
    "CREATE SCHEMA publish",
    """CREATE TABLE publish.dws_sales_m (
        stat_month date, region varchar(16), channel varchar(16),
        order_cnt integer, amount numeric(14,2), cost numeric(14,2), gross_profit numeric(14,2),
        discount_amt numeric(14,2))""",
    "COMMENT ON TABLE publish.dws_sales_m IS '销售月汇总（大区 × 渠道）'",
    "COMMENT ON COLUMN publish.dws_sales_m.stat_month IS '统计月份'",
    "COMMENT ON COLUMN publish.dws_sales_m.region IS '大区'",
    "COMMENT ON COLUMN publish.dws_sales_m.channel IS '渠道'",
    "COMMENT ON COLUMN publish.dws_sales_m.order_cnt IS '订单数'",
    "COMMENT ON COLUMN publish.dws_sales_m.amount IS '销售额（元）'",
    "COMMENT ON COLUMN publish.dws_sales_m.cost IS '成本（元）'",
    "COMMENT ON COLUMN publish.dws_sales_m.gross_profit IS '毛利（元）'",
    "COMMENT ON COLUMN publish.dws_sales_m.discount_amt IS '折扣金额（元）'",
    """CREATE TABLE publish.dws_hr_cost_m (
        stat_month date, dept varchar(16), headcount integer, labor_cost numeric(14,2))""",
    "COMMENT ON TABLE publish.dws_hr_cost_m IS '人力成本月汇总'",
    "COMMENT ON COLUMN publish.dws_hr_cost_m.stat_month IS '统计月份'",
    "COMMENT ON COLUMN publish.dws_hr_cost_m.dept IS '部门'",
    "COMMENT ON COLUMN publish.dws_hr_cost_m.headcount IS '期末人数'",
    "COMMENT ON COLUMN publish.dws_hr_cost_m.labor_cost IS '人力成本（元）'",
    """CREATE TABLE publish.dws_production_d (
        prod_date date, plant varchar(16), output_qty integer, defect_qty integer)""",
    "COMMENT ON TABLE publish.dws_production_d IS '生产日汇总'",
    "COMMENT ON COLUMN publish.dws_production_d.prod_date IS '生产日期'",
    "COMMENT ON COLUMN publish.dws_production_d.plant IS '工厂'",
    "COMMENT ON COLUMN publish.dws_production_d.output_qty IS '产量'",
    "COMMENT ON COLUMN publish.dws_production_d.defect_qty IS '不良数'",
    """CREATE TABLE publish.ads_lead_funnel_m (
        stat_month date, stage varchar(16), stage_no integer, lead_cnt integer)""",
    "COMMENT ON COLUMN publish.ads_lead_funnel_m.stage IS '阶段'",
    "COMMENT ON COLUMN publish.ads_lead_funnel_m.stage_no IS '阶段序号'",
    "COMMENT ON COLUMN publish.ads_lead_funnel_m.lead_cnt IS '数量'",
]


def _rows_sql() -> list[str]:
    sales, hr, prod, lead = [], [], [], []
    for i, m in enumerate(_months()):
        for r, rw in REGIONS.items():
            for c, cw in CHANNELS.items():
                orders = int(100 * rw * cw) + i
                amount = round(orders * 1000.0, 2)
                cost = round(amount * 0.7, 2)
                sales.append(
                    f"('{m}', '{r}', '{c}', {orders}, {amount}, {cost}, {amount - cost}, 10.00)"
                )
        for d, (hc, avg) in DEPTS.items():
            hr.append(f"('{m}', '{d}', {hc + i}, {(hc + i) * avg})")
        for no, (stage, base) in enumerate((("线索", 1000), ("商机", 400), ("签约", 120)), 1):
            lead.append(f"('{m}', '{stage}', {no}, {base + i})")
    for day in range(30):
        d = date(2026, 11, 10).toordinal() + day
        for plant, base in (("苏州工厂", 1200), ("成都工厂", 700)):
            prod.append(f"('{date.fromordinal(d)}', '{plant}', {base + day}, {day % 7})")
    return [
        "INSERT INTO publish.dws_sales_m VALUES " + ", ".join(sales),
        "INSERT INTO publish.dws_hr_cost_m VALUES " + ", ".join(hr),
        "INSERT INTO publish.dws_production_d VALUES " + ", ".join(prod),
        "INSERT INTO publish.ads_lead_funnel_m VALUES " + ", ".join(lead),
    ]


async def reset_dw() -> None:
    """建（或重建）分析库里的表和数据，只读账号只能读 publish。"""
    engine = create_async_engine(DW_URL, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        for stmt in DW_SQL + _rows_sql():
            await conn.execute(text(stmt))
        await conn.execute(text("GRANT USAGE ON SCHEMA publish TO report_ro"))
        await conn.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA publish TO report_ro"))
    await engine.dispose()


async def dw_execute(sql: str) -> None:
    engine = create_async_engine(DW_URL, isolation_level="AUTOCOMMIT")
    async with engine.connect() as conn:
        await conn.execute(text(sql))
    await engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    overrides = {
        "ATLAS_REPORT_DATABASE_URL": TEST_URL,
        "ATLAS_REPORT_REDIS_URL": REDIS_URL,
        "ATLAS_REPORT_REDIS_SERVICE": REDIS_SERVICE,
        "ATLAS_REPORT_OPS_API_KEY": OPS_KEY,
        "ATLAS_REPORT_PROVIDER_KEYS": json.dumps({"dataplatform": PROVIDER_KEY}),
        "ATLAS_REPORT_CORS_ORIGINS": "[]",
    }
    saved = {k: os.environ.get(k) for k in overrides}
    os.environ.update(overrides)

    async def _ensure() -> None:
        engine = create_async_engine(_ADMIN_URL, isolation_level="AUTOCOMMIT")
        async with engine.connect() as conn:
            for name in (TEST_DB, DW_DB):
                if not await conn.scalar(
                    text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}
                ):
                    await conn.execute(text(f"CREATE DATABASE {name}"))
            if not await conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = 'report_ro'")):
                await conn.execute(text(f"CREATE ROLE report_ro LOGIN PASSWORD '{RO_PASSWORD}'"))
        await engine.dispose()
        await reset_dw()

    asyncio.run(_ensure())
    from atlas_report.__main__ import migrate
    from atlas_report.settings import get_settings

    get_settings.cache_clear()
    # 系统参数（settings.py 的 param 字段）不读环境变量：建好设置后直接写上
    settings = get_settings()
    settings.uc_base_url = "http://uc"
    settings.kms_url = "http://kms.invalid"
    settings.schema_check_every_s = 0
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


TABLES = (
    "rp_dashboard_star, rp_filter, rp_chart, rp_dashboard, rp_dataset_metric, "
    "rp_dataset_field, rp_dataset, rp_connection"
)


@pytest.fixture(autouse=True)
async def _clean() -> AsyncIterator[None]:
    from atlas_report.db.session import get_engine, get_sessionmaker
    from atlas_report.settings import get_settings

    assert get_settings().database_url.endswith("/" + TEST_DB)
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    async with get_sessionmaker()() as s:
        await s.execute(text(f"TRUNCATE {TABLES}"))
        await s.commit()
    rt = RedisRuntime(RedisConfig(url=REDIS_URL, service=REDIS_SERVICE))
    raw = rt.commands.raw
    async for key in raw.scan_iter(match=f"atlas:{REDIS_SERVICE}:*", count=500):
        await raw.delete(key)
    await rt.aclose()
    yield
    await get_engine().dispose()


def _params() -> Any:
    from atlas_report.params import Params

    return Params(
        denied_networks=("0.0.0.0/8", "169.254.0.0/16", "10.42.0.0/16", "10.43.0.0/16"),
        slot_wait_s=1,
    )


@dataclass
class Env:
    app: FastAPI
    http: httpx.AsyncClient
    uc: FakeUserCenter
    #: 报表管理员 + 管理层（能看人力成本）
    lina: Person
    #: 普通成员
    wang: Person
    #: 报表管理员，没有数据权限
    zhang: Person

    @staticmethod
    def as_(p: Person) -> dict[str, str]:
        return {"X-Uid": p.uid, "X-Tenant-Id": str(p.tenant)}

    @property
    def rp(self) -> Any:
        return self.app.state.report

    async def add_dw(self, person: Person | None = None, **over: Any) -> dict[str, Any]:
        body = {
            "name": "经营分析库",
            "kind": "postgresql",
            "host": "dw.test",
            "port": 5433,
            "database": DW_DB,
            "schema": "publish",
            "account": "report_ro",
            "password": RO_PASSWORD,
            **over,
        }
        r = await self.http.post(
            "/v1/connections", json=body, headers=self.as_(person or self.lina)
        )
        assert r.status_code == 201, r.text
        return r.json()["connection"]

    async def add_dataset(
        self, conn: str, table: str = "dws_sales_m", person: Person | None = None, **over: Any
    ) -> dict[str, Any]:
        r = await self.http.post(
            "/v1/datasets",
            json={"conn_uuid": conn, "table": table, "time_grain": "month", **over},
            headers=self.as_(person or self.lina),
        )
        assert r.status_code == 201, r.text
        return r.json()

    @staticmethod
    def metric(ds: dict[str, Any], name: str) -> str:
        return next(m["metric_uuid"] for m in ds["metrics"] if m["name"] == name)


def make_app(uc: FakeUserCenter) -> FastAPI:
    from atlas_report.api.app import create_app
    from atlas_report.settings import get_settings

    rt = RedisRuntime(RedisConfig(url=REDIS_URL, service=REDIS_SERVICE))
    app = create_app(
        settings=get_settings(),
        uc_transport=httpx.ASGITransport(app=uc.app()),
        kms=KmsClient(LOCAL_KMS),
        redis=rt.commands,
        resolver=resolver,
        params=_params(),
    )
    app.state.report.redis_rt = rt
    app.state.report.today = lambda: TODAY
    return app


@pytest.fixture
async def env() -> AsyncIterator[Env]:
    uc = FakeUserCenter()
    lina = uc.add("李娜", "lina", manager=True, uid="00000000-0000-7000-8000-0000000000a1")
    wang = uc.add("王磊", "wang", uid="00000000-0000-7000-8000-0000000000b2")
    zhang = uc.add("张伟", "zhang", manager=True, uid="00000000-0000-7000-8000-0000000000c3")
    app = make_app(uc)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://report"
    ) as http:
        try:
            yield Env(app, http, uc, lina, wang, zhang)
        finally:
            await app.state.report.aclose()


__all__ = ["TENANT", "Env"]
