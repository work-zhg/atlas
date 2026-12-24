"""查数：哪些 SQL 能跑、结果对不对得上、到点领活、旧数顶多久、放上指标端口。"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import pymysql
import pytest
from atlas_monitoring.errors import Invalid, Unavailable
from atlas_monitoring.metrics import MetricSpec
from atlas_monitoring.metrics.analytics import _translate, check_sql, to_result
from fakes import World, definition
from prometheus_client import CollectorRegistry, generate_latest

SPEC = MetricSpec("…", ("tenant", "model"), ("cost",), 5)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a FROM dw.x",
        "WITH t AS (SELECT a FROM dw.x) SELECT a FROM t JOIN dw.y USING (a)",
        "SELECT a FROM dw.x UNION ALL SELECT a FROM dw.y",
        "SELECT a FROM (SELECT a FROM dw.x) s -- 注释",
    ],
)
def test_queries_that_may_run(sql: str) -> None:
    assert set(check_sql(sql, ["dw"])) <= {"dw.x", "dw.y"}


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM dw.x",
        "SELECT 1; SELECT 2",
        "SELECT a FROM x",
        "SELECT a FROM ods.x",
        "SELECT a FROM other.dw.x",
        "SELECT a FROM dw.x WHERE b IN (SELECT b FROM mysql.user)",
        "WITH t AS (SELECT a FROM ods.x) SELECT a FROM t",
        "SELECT 1",
        "INSERT INTO dw.x SELECT * FROM dw.y",
        "SELEC a",
    ],
)
def test_queries_that_may_not(sql: str) -> None:
    with pytest.raises(Invalid) as caught:
        check_sql(sql, ["dw"])
    assert caught.value.code == "SQL_NOT_ALLOWED"


def test_cells() -> None:
    big = 2**60 + 1
    row = (Decimal("1.5"), dt.date(2026, 12, 24), None, b"x", big)
    result = to_result(["a", "b", "c", "d", "e"], [row], 1, None)
    assert result.rows == [{"a": 1.5, "b": "2026-12-24", "c": None, "d": "x", "e": str(big)}]
    assert [c.numeric for c in result.columns] == [True, False, True, False, False]
    with pytest.raises(Invalid):
        to_result(["a", "a"], [], 1, None)


@pytest.mark.parametrize(
    ("names", "rows", "said"),
    [
        (["tenant", "cost"], [("甲", 1)], "没有这些列：model"),
        (["tenant", "model", "cost", "calls"], [("甲", "A", 1, 2)], "calls"),
        (["tenant", "model", "cost"], [("甲", "A", "多")], "不是数字"),
        (["tenant", "model", "cost"], [("甲", "A", 1), ("甲", "A", 2)], "「甲 / A」有好几行"),
    ],
)
def test_shape_must_match(names: list[str], rows: list[Any], said: str) -> None:
    with pytest.raises(Invalid) as caught:
        SPEC.shape(to_result(names, rows, 1, None))
    assert said in caught.value.message


def test_whole_numbers_read_like_ids() -> None:
    (row,) = SPEC.shape(to_result(["tenant", "model", "cost"], [(7, None, 1)], 1, None))
    assert row == {"tenant": "7", "model": "", "cost": 1.0}


def test_refused_or_unreachable() -> None:
    assert isinstance(_translate(pymysql.err.OperationalError(2003, "no")), Unavailable)
    assert isinstance(_translate(ConnectionResetError()), Unavailable)
    assert isinstance(_translate(pymysql.err.ProgrammingError(1064, "syntax")), Invalid)


def exported(world: World) -> str:
    registry = CollectorRegistry()
    registry.register(world.m.board)
    return generate_latest(registry).decode()


async def test_collected_numbers_reach_the_metrics_port(world: World) -> None:
    config = await world.publish(definition())
    await world.collect()
    text = exported(world)
    labels = f'config="{config}",d_model="模型 A",d_tenant_name="企业甲"'
    assert f"biz_model_cost{{{labels}}} 8030.0" in text
    assert 'sql_metric_consecutive_failures{name="企业本月模型费用偏高"} 0.0' in text


async def test_runs_only_when_due(world: World) -> None:
    await world.publish(definition())
    world.analytics.ran.clear()
    await world.collect()
    await world.collect()
    assert len(world.analytics.ran) == 1
    world.clock.forward(minutes=5)
    await world.collect()
    assert len(world.analytics.ran) == 2


async def test_failure_keeps_old_numbers_for_a_while(world: World) -> None:
    config = await world.publish(definition())
    await world.collect()
    world.analytics.error = Unavailable("ANALYTICS_STALE", "dw.calls 的数据晚了 9 分钟")
    world.clock.forward(minutes=5)
    await world.collect()
    assert "biz_model_cost{" in exported(world)
    metric = (await world.m.metrics.of([config]))[config]
    assert (metric.failures, metric.error) == (1, "dw.calls 的数据晚了 9 分钟")
    # 5 分钟一次、最多顶 3 次：到第 20 分钟就撤掉
    world.clock.forward(minutes=15)
    await world.collect()
    assert "biz_model_cost{" not in exported(world)
    assert "sql_metric_consecutive_failures" in exported(world)
    world.analytics.error = None
    world.clock.forward(minutes=5)
    await world.collect()
    assert "biz_model_cost{" in exported(world)


async def test_unexpected_error_does_not_stop_the_others(world: World) -> None:
    bad = await world.publish(definition(name="坏的"))
    good = await world.publish(definition(name="好的"))
    run = world.analytics.run
    calls = 0

    async def once(sql: str) -> Any:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("意外")
        return await run(sql)

    world.analytics.run = once  # type: ignore[method-assign]
    await world.collect()
    metrics = await world.m.metrics.of([bad, good])
    assert (metrics[bad].failures, metrics[good].failures) == (1, 0)


async def test_total_series_is_capped(world: World) -> None:
    config = await world.publish(definition())
    await world.collect()
    world.m.settings.max_series = 100
    world.analytics.rows = [(f"企业{i}", "A", i, i) for i in range(60)]
    world.clock.forward(minutes=5)
    await world.collect()
    assert "总上限" in str((await world.m.metrics.of([config]))[config].error)
    with pytest.raises(Invalid) as caught:
        await world.publish(definition(name="另一条"))
    assert caught.value.code == "TOO_MANY_SERIES"
