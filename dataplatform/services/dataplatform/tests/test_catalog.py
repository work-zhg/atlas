from __future__ import annotations

import socket
from dataclasses import replace
from datetime import date
from typing import Any
from uuid import uuid4

import asyncpg
import pytest
from atlas_base import localize
from atlas_dataexport import ExportColumn
from atlas_dataplatform.calendar import BizCalendar
from atlas_dataplatform.catalog import (
    ColumnPolicy,
    ReadMode,
    SourceError,
    SqlInspector,
    TaskGraph,
    TaskKind,
    TransformFile,
    load_topics,
)
from atlas_dataplatform.catalog.definitions import parse
from atlas_dataplatform.catalog.model import Column
from atlas_dataplatform.catalog.names import about, title_of, topic_title
from atlas_dataplatform.catalog.policy import warehouse_type
from atlas_dataplatform.errors import Invalid
from atlas_dataviews import Every
from business import VIEWS
from fakes import beijing

HEAD = """/*
title: 测试
description: 测试
layer: dwd
primary_key: [tenant_uuid]
columns:
  - tenant_uuid | VARCHAR(36) | 企业编号
  - biz_date | DATE | 业务日期
  - n | BIGINT | 个数（个）
*/
"""


def _file(sql: str) -> TransformFile:
    return parse("dwd_test", HEAD + sql, topic=None)


def _problems(sql: str) -> str:
    return "\n".join(str(v) for v in SqlInspector(_file(sql)).check())


GOOD = (
    "SELECT a.tenant_uuid, a.biz_date, COUNT(*) AS n FROM ods_a AS a "
    "JOIN ods_b AS b ON a.tenant_uuid = b.tenant_uuid AND a.x = b.x "
    "WHERE a.biz_date = :biz_date GROUP BY a.tenant_uuid, a.biz_date"
)


def test_repo_definitions_pass() -> None:
    topics = load_topics()
    assert {f.code for f in topics.files} == {
        "dim_agent", "dim_tenant", "dim_thread", "dim_user", "dwd_model_call",
        "dws_model_usage_day", "dws_tenant_usage_day",
    }  # fmt: skip
    assert [str(v) for f in topics.files for v in SqlInspector(f).check()] == []


VIEW = """view:
  kind: tenant
  about: 每天一行 | One row per day
"""


@pytest.mark.parametrize(
    ("before", "after", "why"),
    [
        ("每天一行 | One row per day", "每天一行", "about 应为"),
        ("kind: tenant", "kind: everyone", "everyone"),
        ("  about", "  every: hour\n  about", "hour"),
    ],
)
def test_view_marks_are_complete(before: str, after: str, why: str) -> None:
    head = HEAD.replace("layer: dwd\n", "layer: dwd\n" + VIEW)
    marks = parse("dwd_test", head + GOOD, topic=None).view
    assert marks is not None
    assert (marks.kind.value, marks.every.value, marks.about["en-US"]) == (
        "tenant",
        "day",
        "One row per day",
    )
    with pytest.raises(ValueError, match=why):
        parse("dwd_test", head.replace(before, after) + GOOD, topic=None)


def test_good_sql_and_upstreams() -> None:
    inspector = SqlInspector(_file(GOOD))
    assert inspector.check() == []
    assert inspector.tables() == ["ods_a", "ods_b"]


@pytest.mark.parametrize(
    ("sql", "why"),
    [
        (GOOD.replace("a.tenant_uuid = b.tenant_uuid AND ", ""), "必须包含两表 tenant_uuid 相等"),
        (GOOD.replace("b.tenant_uuid AND a.x", "b.tenant_uuid OR a.x"), "两表 tenant_uuid 相等"),
        (GOOD.replace(" ON a.tenant_uuid = b.tenant_uuid AND a.x = b.x", ""), "两表 tenant_uuid"),
        (GOOD.replace("GROUP BY a.tenant_uuid, ", "GROUP BY "), "GROUP BY 必须包含 tenant_uuid"),
        (GOOD.replace("SELECT a.tenant_uuid", "SELECT MAX(a.tenant_uuid) AS tenant_uuid"), "原样"),
        (GOOD.replace("ods_a AS a", "ods.ods_a AS a"), "表名不能包含库名"),
        (GOOD.replace("ods_b AS b", "FILES('path' = 'file:///x') AS b"), "不支持表函数"),
        (
            GOOD.replace("WHERE ", "WHERE a.x IN (SELECT x FROM ods_c) AND "),
            "子查询仅支持用于 FROM",
        ),
        (
            GOOD.replace("COUNT(*) AS n", "ROW_NUMBER() OVER (PARTITION BY a.x) AS n").split(
                " GROUP"
            )[0],
            "PARTITION BY 必须包含 tenant_uuid",
        ),
        (GOOD.replace("AS n", "AS m"), "不一致"),
        (GOOD.replace(":biz_date", "'2026-12-22'"), "必须使用 :biz_date"),
        (GOOD + "; DROP TABLE ods_a", "仅支持单条 SELECT"),
    ],
)
def test_isolation_rules(sql: str, why: str) -> None:
    assert why in _problems(sql)


async def test_live_tasks_include_every_upstream(world: Any) -> None:
    graph = await world.dp.catalog.graph()
    assert {t.code for t in graph.live()} == {t.code for t in graph.tasks.values()}
    daily = [
        replace(t, table=replace(t.table, every=Every.DAY)) if t.code != "dwd_model_call" else t
        for t in graph.tasks.values()
    ]
    live = {t.code for t in TaskGraph(daily).live()}
    assert not live & {"dws_model_usage_day", "dws_tenant_usage_day", "ods_tenant"}
    assert live >= {"dwd_model_call", "dim_user", "ods_user", "ods_dept", "ods_model_call"}


def test_types() -> None:
    assert warehouse_type("uuid") == "VARCHAR(36)"
    assert warehouse_type("character varying(128)") == "STRING"
    assert warehouse_type("numeric(18,6)") == "DECIMAL(18,6)"
    assert warehouse_type("timestamp with time zone") == "DATETIME"
    assert warehouse_type("jsonb") is None


def test_column_policy() -> None:
    old = [Column("a", "INT", "甲"), Column("b", "STRING", "乙")]
    more = ColumnPolicy.judge(old, [*old, Column("c", "INT", "丙")])
    assert not more.blocked
    assert [c.name for c in more.added] == ["c"]
    less = ColumnPolicy.judge(old, old[:1])
    assert less.blocked
    assert "缺少列 b" in less.describe()
    assert not ColumnPolicy.judge(old, [Column("a", "SMALLINT", "甲"), old[1]]).blocked
    wide = ColumnPolicy.judge(old, [Column("a", "BIGINT", "甲"), old[1]])
    assert "列 a 由 INT 变更为 BIGINT，类型不兼容" in wide.describe()


async def test_manifest_becomes_tables_and_tasks(world: Any) -> None:
    graph = await world.dp.catalog.graph()
    assert len(graph) == 14
    call = graph.by_code("ods_model_call")
    assert (call.kind, call.read_mode, call.time_column) == (
        TaskKind.SYNC,
        ReadMode.APPEND,
        "started_at",
    )
    assert call.table.primary_key == ("call_uuid",)
    assert (call.table.retention_months, call.table.thin_after_days) == (13, None)
    assert {c.name: c.type for c in call.table.columns}["cost"] == "DECIMAL(18,6)"
    assert {c.name: (c.title, c.unit) for c in call.table.columns}["cost"] == ("费用", "元")
    user = graph.by_code("ods_user")
    assert user.table.primary_key == ("biz_date", "user_uuid")
    assert user.table.thin_after_days == 90
    dwd = graph.by_code("dwd_model_call")
    assert {graph.tasks[u].code for u in dwd.upstreams} == {
        "ods_model_call", "ods_api_key", "dim_user", "dim_agent", "dim_thread",
    }  # fmt: skip
    down = {graph.tasks[u].code for u in graph.downstreams([user.task_uuid])}
    assert down == {
        "dim_user", "dwd_model_call", "dws_model_usage_day", "dws_tenant_usage_day",
    }  # fmt: skip


async def test_password_is_only_kept_encrypted(world: Any) -> None:
    (row,) = await world.dp.catalog.sources()
    assert world.business.spec.password not in row.password_kms
    assert (await world.dp.catalog.source_spec(row.source_uuid)) == world.business.spec


async def test_new_column_is_added_missing_one_stops_the_sync(world: Any) -> None:
    catalog, business = world.dp.catalog, world.business
    agent = next(v for v in VIEWS if v.name == "agent")
    more = replace(
        agent, columns=(*agent.columns, ExportColumn("kind", "类型", expr="'native'::text"))
    )
    business.publish(tuple(more if v is agent else v for v in VIEWS))
    notes = await catalog.refresh_sources()
    assert [n.message for n in notes] == ["新增列 kind"]
    table = await world.table("ods_agent")
    assert "kind" in {c.name for c in table.columns}

    business.publish(VIEWS)
    notes = await catalog.refresh_sources()
    assert [n.message for n in notes] == ["缺少列 kind"]
    task = (await catalog.graph()).by_code("ods_agent")
    assert (await catalog.schema_change(task, business.spec)).blocked


async def test_withdrawn_view_disables_the_task(world: Any) -> None:
    world.business.publish(tuple(v for v in VIEWS if v.name != "agent"))
    notes = await world.dp.catalog.refresh_sources()
    assert [n.message for n in notes] == ["导出清单中已无 ods_agent，停止同步"]
    graph = await world.dp.catalog.graph()
    assert graph.by_code("ods_agent") is None
    assert graph.by_code("dim_agent").absent == ("ods_agent",)


async def test_unreachable_source_keeps_last_definition(world: Any) -> None:
    good = world.dp.catalog.reader

    class Down:
        async def manifest(self, source: Any) -> Any:
            raise SourceError("连不上", retryable=True)

    world.dp.catalog.reader = Down()
    notes = await world.dp.catalog.refresh_sources()
    world.dp.catalog.reader = good
    assert [n.message for n in notes] == ["连不上"]
    assert len(await world.dp.catalog.graph()) == 14
    (row,) = await world.dp.catalog.sources()
    assert (row.status, row.status_reason) == ("unreachable", "连不上")


@pytest.mark.parametrize(
    ("raw", "said"),
    [
        (socket.gaierror(-2, "Name or service not known"), "地址解析失败"),
        (TimeoutError(), "连接超时"),
        (asyncpg.TooManyConnectionsError("sorry, too many clients already"), "数据库连接数已满"),
        (asyncpg.CannotConnectNowError("starting up"), "数据库正在重启或查询被中止"),
    ],
)
async def test_unreachable_source_says_why_in_words(
    world: Any, monkeypatch: pytest.MonkeyPatch, raw: Exception, said: str
) -> None:
    async def connect(**_: Any) -> Any:
        raise raw

    monkeypatch.setattr(asyncpg, "connect", connect)
    (note, *_) = await world.dp.catalog.refresh_sources()
    assert note.message == f"{note.source} 连接失败：{said}"


async def test_wrong_password_is_refused(world: Any) -> None:
    spec, reader = world.business.spec, world.dp.catalog.reader
    with pytest.raises(Invalid):
        await world.dp.catalog.register_source(replace(spec, password="wrong"))
    start, end = BizCalendar(world.dp.calendar.timezone, world.dp.calendar.open_at).range(
        date(2026, 12, 22)
    )
    assert await reader.count(spec, "user", time_column=None, start=start, end=end) == 0
    empty = await reader.mark(spec, "user", time_column=None, start=start, end=end)
    world.business.add("person", tenant_uuid=uuid4(), user_uuid=uuid4(), user_name="小王")
    one = await reader.mark(spec, "user", time_column=None, start=start, end=end)
    assert (empty.rows, one.rows, str(one) != str(empty)) == (0, 1, True)
    calls = await reader.mark(spec, "model_call", time_column="started_at", start=start, end=end)
    assert (calls.digest, str(calls)) == (None, "0"), "只加不改的表，数行数就够"
    with pytest.raises(SourceError):
        await reader.count(spec, "person", time_column=None, start=start, end=end)


def test_calendar() -> None:
    from datetime import time
    from zoneinfo import ZoneInfo

    c = BizCalendar(ZoneInfo("Asia/Shanghai"), time(2))
    assert c.range(date(2026, 12, 22)) == (beijing("2026-12-22 00:00"), beijing("2026-12-23 00:00"))
    assert c.due(beijing("2026-12-23 01:59")) == date(2026, 12, 21)
    assert c.due(beijing("2026-12-23 02:00")) == date(2026, 12, 22)
    assert c.deadline(date(2026, 12, 22), time(7)) == beijing("2026-12-23 07:00")


def test_built_in_tables_and_topics_have_english_names() -> None:
    topics = load_topics()
    for table in topics.files:
        named = (title_of(table), about(table))  # type: ignore[arg-type]
        assert named == (table.title, table.description)
        assert all(localize(words, "en-US") != words for words in named), table.code
    for topic in topics.topics:
        title = topic_title(topic.code, topic.title)
        assert title == topic.title and localize(title, "en-US") != title
