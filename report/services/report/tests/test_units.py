"""纯函数：指标表达式、两种方言生成的 SQL、看板筛选绑定、地址检查、对比期。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from atlas_report.access import Visibility
from atlas_report.connections import (
    AddressGuard,
    ConnectionSpec,
    DbKind,
    DorisDialect,
    PostgresDialect,
    SslMode,
    UnsafeAddress,
)
from atlas_report.dashboards import BoardFilter, FilterBinding, time_range
from atlas_report.datasets import (
    DatasetDef,
    DatasetSource,
    ExprError,
    FieldDef,
    MetricDef,
    MetricExpr,
    TimeGrain,
    suggest_type,
)
from atlas_report.datasets.service import _grain
from atlas_report.errors import Invalid
from atlas_report.query import (
    Compare,
    ComparePeriod,
    Condition,
    DimRef,
    Sort,
    SqlCompiler,
    StructuredQuery,
)


@dataclass
class F:
    code: str
    label: str
    kind: str
    db_type: str = "numeric"


FIELDS = [
    F("stat_month", "月份", "time", "date"),
    F("region", "大区", "dimension", "varchar"),
    F("order_cnt", "订单数", "number", "integer"),
    F("amount", "销售额", "number"),
    F("gross_profit", "毛利", "number"),
    F("cost", "成本", "number"),
]


# ── 时间粒度


def test_a_time_field_needs_a_chosen_grain() -> None:
    """不从表名猜：猜错了图表按错误的粒度汇总，看不出来。"""
    assert _grain("stat_day", TimeGrain.DAY) == "day"
    assert _grain(None, TimeGrain.DAY) is None
    with pytest.raises(Invalid, match="时间粒度"):
        _grain("stat_day", None)


# ── 指标表达式


def test_expr_ratio_text_and_display() -> None:
    e = MetricExpr.parse("SUM([毛利]) / SUM([销售额])", FIELDS)
    assert e.text() == "SUM(gross_profit) / SUM(amount)"
    assert e.display({f.code: f.label for f in FIELDS}) == "SUM([毛利]) / SUM([销售额])"
    assert e.cols == ("gross_profit", "amount")
    assert e.is_ratio


def test_expr_full_width_and_row_level_arithmetic() -> None:
    e = MetricExpr.parse("SUM(【销售额】 − [成本]) ÷ SUM(订单数)", FIELDS)
    assert e.text() == "SUM(amount - cost) / SUM(order_cnt)"


def test_expr_count_distinct_and_star() -> None:
    assert MetricExpr.parse("COUNT(DISTINCT [大区])", FIELDS).text() == "COUNT(DISTINCT region)"
    assert MetricExpr.parse("count(*) * 2", FIELDS).text() == "COUNT(*) * 2"


@pytest.mark.parametrize(
    ("src", "message"),
    [
        ("", "还没写表达式"),
        ("SUM([大区])", "[大区] 不是数值，不能求和；要数有几个不同的值，用 COUNT(DISTINCT [大区])"),
        ("[销售额]", "[销售额] 要放进函数里，比如 SUM([销售额])"),
        ("SUM(AVG([毛利]))", "函数里不能再套函数"),
        ("MEDIAN([毛利])", "不支持函数「MEDIAN」"),
        ("SUM([库存])", "数据集里没有字段「库存」"),
        ("SUM([毛利]", "少了右括号"),
        ("SUM([毛利]) SUM([成本])", "前面少了运算符"),
        ("1 + 2", "至少要有一个函数"),
        ("SUM([毛利]) ; drop table x", "不认识「;」"),
    ],
)
def test_expr_errors(src: str, message: str) -> None:
    with pytest.raises(ExprError) as e:
        MetricExpr.parse(src, FIELDS)
    assert message in e.value.message


def test_expr_avg_of_ratio_warns() -> None:
    e = MetricExpr.parse("AVG([毛利] / [销售额])", FIELDS)
    assert e.warnings and "一样重" in e.warnings[0]


def test_suggest_type() -> None:
    ratio = MetricExpr.parse("SUM([毛利]) / SUM([销售额])", FIELDS)
    assert suggest_type(ratio, 0.29, FIELDS) == "percent"
    assert suggest_type(ratio, 3.5, FIELDS) == "decimal"
    assert suggest_type(MetricExpr.parse("SUM([订单数])", FIELDS), 10, FIELDS) == "integer"
    assert suggest_type(MetricExpr.parse("SUM([销售额])", FIELDS), 10.5, FIELDS) == "decimal"


# ── 生成 SQL


def _defn() -> DatasetDef:
    fields = {f.code: FieldDef(f.code, f.label, f.kind, False, None, f.db_type) for f in FIELDS}
    gpm = uuid4()
    amount = uuid4()
    return DatasetDef(
        dataset_uuid=uuid4(),
        conn_uuid=uuid4(),
        source=DatasetSource.TABLE,
        table="dws_sales_m",
        name="销售月汇总",
        visibility=Visibility.PUBLIC,
        version=3,
        time_field="stat_month",
        time_grain="month",
        fields=fields,
        metrics={
            gpm: MetricDef(
                gpm,
                "毛利率",
                "percent",
                None,
                MetricExpr.parse("SUM([毛利]) / SUM([销售额])", FIELDS),
            ),
            amount: MetricDef(
                amount, "销售额", "decimal", None, MetricExpr.parse("SUM([销售额])", FIELDS)
            ),
        },
        missing=frozenset(),
    )


def _spec(kind: DbKind) -> ConnectionSpec:
    return ConnectionSpec(
        kind, "h", 1, "db", "publish" if kind is DbKind.POSTGRESQL else None, SslMode.DISABLE, "ro"
    )


def _query(defn: DatasetDef) -> tuple[StructuredQuery, list[Condition]]:
    gpm = next(u for u, m in defn.metrics.items() if m.name == "毛利率")
    q = StructuredQuery(
        dataset=defn.dataset_uuid,
        dims=[DimRef(field="stat_month", grain="quarter"), DimRef(field="region")],
        metrics=[gpm],
        filters=[Condition(field="region", op="not_in", values=["西北"])],
        sort=Sort(by="m0", dir="desc"),
        limit=100,
    )
    conds = [
        Condition(
            field="stat_month", op="range", values=["2026-01-01", "2026-12-01"], source="board"
        ),
        Condition(field="region", op="in", values=["华东", "华南"], source="board"),
    ]
    return q, conds


def test_postgres_sql() -> None:
    defn = _defn()
    q, conds = _query(defn)
    c = SqlCompiler.compile(defn, q, conds, PostgresDialect(), _spec(DbKind.POSTGRESQL), limit=100)
    assert c.sql == (
        'SELECT to_char("stat_month", \'YYYY-"Q"Q\') AS "d0", "region" AS "d1", '
        '(CAST(SUM("gross_profit") AS DOUBLE PRECISION) / NULLIF(SUM("amount"), 0)) AS "m0"\n'
        'FROM "publish"."dws_sales_m"\n'
        'WHERE NOT ("region" = ANY($1)) AND "stat_month" >= CAST($2 AS DATE) '
        'AND "stat_month" < CAST($3 AS DATE) AND "region" = ANY($4)\n'
        "GROUP BY 1, 2\n"
        "ORDER BY 3 DESC, 1, 2\n"
        "LIMIT 101"
    )
    assert c.params == [["西北"], date(2026, 1, 1), date(2026, 12, 1), ["华东", "华南"]]


def test_doris_sql_escapes_percent_and_uses_driver_params() -> None:
    defn = _defn()
    q, conds = _query(defn)
    q = q.model_copy(update={"dims": [DimRef(field="stat_month", grain="month")]})
    c = SqlCompiler.compile(defn, q, conds, DorisDialect(), _spec(DbKind.DORIS), limit=100)
    assert "DATE_FORMAT(`stat_month`, '%%Y-%%m') AS `d0`" in c.sql
    assert "FROM `dws_sales_m`" in c.sql
    assert "`region` IN (%s, %s)" in c.sql
    assert "NOT (`region` IN (%s))" in c.sql
    assert "CAST(SUM(`gross_profit`) AS DOUBLE) / NULLIF(SUM(`amount`), 0)" in c.sql
    # 驱动做 % 格式化：转义后的 %% 变回 %，参数各就各位
    rendered = c.sql % tuple(repr(str(p)) for p in c.params)
    assert "'%Y-%m'" in rendered


# ── 看板筛选绑定


def _filters() -> list[BoardFilter]:
    return [
        BoardFilter(
            filter_uuid=uuid4(), kind="time", title="时间", props={"grain": "month"}, links={}
        ),
        BoardFilter(
            filter_uuid=uuid4(),
            kind="dimension",
            title="大区",
            field_code="region",
            props={},
            links={},
        ),
        BoardFilter(
            filter_uuid=uuid4(),
            kind="dimension",
            title="渠道",
            field_code="channel",
            props={},
            links={},
        ),
    ]


NOW = datetime(2026, 12, 9, 23, 30, tzinfo=ZoneInfo("Asia/Shanghai"))


def test_time_presets() -> None:
    today = NOW
    assert time_range("month", "ytd", today) == (date(2026, 1, 1), date(2027, 1, 1))
    assert time_range("month", "l12", today) == (date(2026, 1, 1), date(2027, 1, 1))
    assert time_range("month", "ly", today) == (date(2025, 1, 1), date(2026, 1, 1))
    assert time_range("day", "l7", today) == (date(2026, 12, 3), date(2026, 12, 10))
    assert time_range("month", {"from": "2026-03", "to": "2026-05"}, today) == (
        date(2026, 3, 1),
        date(2026, 6, 1),
    )
    assert time_range("month", "all", today) is None


def test_bind_auto_and_skips() -> None:
    defn = _defn()
    t, reg, ch = _filters()
    b = FilterBinding.bind(
        [t, reg, ch],
        {str(t.filter_uuid): "ytd", str(reg.filter_uuid): ["华东"], str(ch.filter_uuid): ["电商"]},
        None,
        defn,
        NOW,
    )
    assert [c.field for c in b.conditions] == ["stat_month", "region"]
    # 数据集没有渠道：不受影响
    assert [s["title"] for s in b.skipped] == ["渠道"]


def test_bind_grain_mismatch_and_links() -> None:
    defn = _defn()
    t, reg, _ = _filters()
    t.props = {"grain": "day"}
    chart = str(uuid4())
    reg.links = {chart: None}
    b = FilterBinding.bind(
        [t, reg],
        {str(t.filter_uuid): "l7", str(reg.filter_uuid): ["华东"]},
        chart,
        defn,
        NOW,
    )
    assert b.conditions == []
    assert {s["title"] for s in b.skipped} == {"时间", "大区"}


def test_shifted_yoy_and_pop() -> None:
    defn = _defn()
    conds = [Condition(field="stat_month", op="range", values=["2026-01-01", "2026-12-01"])]
    yoy, _ = ComparePeriod(Compare.YOY).shifted(conds, defn)
    assert yoy is not None and yoy[0].values == ["2025-01-01", "2025-12-01"]
    pop, _ = ComparePeriod(Compare.POP).shifted(conds, defn)
    assert pop is not None and pop[0].values == ["2025-02-01", "2026-01-01"]
    none, note = ComparePeriod(Compare.YOY).shifted([], defn)
    assert none is None and note == "没有时间范围，不能比"


# ── 地址检查


async def test_address_guard() -> None:
    async def resolve(host: str) -> list[str]:
        return {
            "good": ["203.0.113.20"],
            "rebind": ["203.0.113.20", "10.43.0.9"],
            "v6": ["::ffff:10.43.0.9"],
        }[host]

    guard = AddressGuard(resolve)
    denied = ("10.43.0.0/16", "127.0.0.0/8")
    assert await guard.pinned("good", denied) == "203.0.113.20"
    for host in ("rebind", "v6", "127.0.0.1", "0.0.0.0"):
        with pytest.raises(UnsafeAddress):
            await guard.pinned(host, denied)


async def test_platform_networks_come_from_deployment() -> None:
    """平台网段由部署注入：系统参数里没写也拒绝；例外名单能放行集群里专门放的演示库。"""

    async def resolve(host: str) -> list[str]:
        return {"demo": ["10.99.99.99"], "svc": ["10.96.0.10"], "corp": ["10.8.0.5"]}[host]

    guard = AddressGuard(resolve, platform_networks=["10.96.0.0/12", "10.244.0.0/16"])
    assert await guard.pinned("corp", ()) == "10.8.0.5"  # 企业内网的库照常能连
    for host in ("svc", "demo"):
        with pytest.raises(UnsafeAddress):
            await guard.pinned(host, ())
    assert await guard.pinned("demo", (), ["10.99.99.99/32"]) == "10.99.99.99"


# ── 系统参数：进程里留几秒、同时只读一次（取数请求不再另占一个数据库连接）


async def test_params_single_flight() -> None:
    import asyncio

    from atlas_report.params import ParamSource

    class SlowConfig:
        calls = 0

        async def get_many(self, *keys: object) -> list[object]:
            SlowConfig.calls += 1
            await asyncio.sleep(0.05)
            return [k.default for k in keys]  # type: ignore[attr-defined]

    source = ParamSource(SlowConfig(), ttl_s=0.2)  # type: ignore[arg-type]
    got = await asyncio.gather(*[source.load() for _ in range(20)])
    assert SlowConfig.calls == 1
    assert {p.row_limit for p in got} == {5000}
    await asyncio.sleep(0.25)
    await source.load()
    assert SlowConfig.calls == 2


# ── 显示名：一页的人一次取，5 分钟内不再问


async def test_names_are_fetched_in_one_batch() -> None:
    import httpx
    from atlas_report.access.usercenter import UserCenterGateway
    from fakes import FakeUserCenter

    uc = FakeUserCenter()
    people = [uc.add(f"人{i}", f"a{i}") for i in range(3)]
    gateway = UserCenterGateway(
        "http://uc",
        app_code="report",
        data_code="ReportDataset",
        transport=httpx.ASGITransport(app=uc.app()),
    )
    gone = "00000000-0000-7000-8000-0000000000ff"
    wanted = [p.uid for p in people] + [gone, "system", ""]
    tenant = people[0].tenant
    names = await gateway.names(tenant, wanted)
    assert [names[p.uid] for p in people] == ["人0", "人1", "人2"]
    # 查不到的、不是用户的，原样给
    assert names[gone] == gone and names["system"] == "system" and "" not in names
    assert await gateway.names(tenant, wanted) == names
    assert uc.calls == [("POST", "/open/v1/users/batch")]
    # 用户中心连不上：缓存过的照给，其余给 uid
    uc.down = True
    other = str(uuid4())
    assert await gateway.names(tenant, [people[0].uid, other]) == {
        people[0].uid: "人0",
        other: other,
    }
    await gateway.aclose()
