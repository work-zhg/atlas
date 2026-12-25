"""报表平台测试夹具。

★ 不连任何外部服务：元数据库在内存里（mock_pg），Redis 是进程内的（unit_env），分析库是替身
  （fake_dw.py：publish 这个 Schema 里放几张汇总表，只读账号 report_ro），每个用例都是新的。
★ 指标库也是替身（fake_prom.py）：记下发来的 PromQL，按用例给的序列回答。
★ 用户中心是进程内的替身（fakes.py）；KMS 是客户端库的 LocalKms；地址解析是测试表：
  dw.test → 127.0.0.1（系统参数里放行本机），svc.test → 10.43.0.5（平台网段，拒绝）。
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import mock_pg
import pytest
from atlas_kmsclient import KmsClient, LocalKms
from atlas_redis import RedisConfig, RedisRuntime
from fake_dw import FakeWarehouse, Table
from fake_prom import FakePrometheus
from fakes import TENANT, FakeUserCenter, Person
from fastapi import FastAPI

TEST_DB = "atlas_report_test"
DW_DB = "atlas_report_dw_test"
TEST_URL = f"postgresql+asyncpg://unit-test.invalid/{TEST_DB}"
DW_URL = f"postgresql+asyncpg://unit-test.invalid/{DW_DB}"
REDIS_URL = "redis://unit-test.invalid:6379/13"
REDIS_SERVICE = "report-test"
OPS_KEY = "ops-test-key"
#: 数据平台登记连接用的那一把（和运营中心的不是同一把）
PROVIDER_KEY = "provider-test-key"
RO_PASSWORD = "ro-pass-1"
#: 演示数据的「今天」：今年 = 2026-01 ~ 2026-11
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai"))

LOCAL_KMS = LocalKms()

HOSTS = {"dw.test": ["127.0.0.1"], "prom.test": ["127.0.0.1"], "svc.test": ["10.43.0.5"]}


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


#: 列名里有这几样的：文本、整数、金额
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
    """分析库：只读账号 report_ro，和一个能写的 atlas。"""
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


def _claim_due(params: dict[str, Any]) -> tuple[list[str], list[Any]]:
    """定时核对抢活的那条 UPDATE（datasets/job.py 的 _CLAIM）：到期的、没核对过的先来，打上时间。"""
    now = datetime.now(UTC)
    due = now - timedelta(minutes=params["due"])
    rows = [
        r
        for r in mock_pg.table("rp_dataset", TEST_DB)
        if r["source"] == "table"
        and (r["schema_checked_at"] is None or r["schema_checked_at"] < due)
    ]
    rows.sort(key=lambda r: (r["schema_checked_at"] is not None, r["schema_checked_at"] or now))
    for r in rows[: params["batch"]]:
        r["schema_checked_at"] = now
    names = ["dataset_uuid", "tenant_uuid"]
    return names, [tuple(r[n] for n in names) for r in rows[: params["batch"]]]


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

    from atlas_report.settings import get_settings

    get_settings.cache_clear()
    # 系统参数（settings.py 的 param 字段）不读环境变量：建好设置后直接写上
    settings = get_settings()
    settings.uc_base_url = "http://uc"
    settings.kms_url = "http://kms.invalid"
    settings.schema_check_every_s = 0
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
    mock_pg.on_sql("UPDATE rp_dataset SET schema_checked_at = now()", _claim_due)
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
            "port": 5432,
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
    app.state.report.now = lambda: NOW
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
