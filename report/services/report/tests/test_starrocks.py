"""StarRocks 方言：连一个真的（和数据平台测试用同一个，地址是 ATLAS_TEST_STARROCKS，连不上就跳过）。
只在自己建的库 report_dialect_test 里读写。"""

from __future__ import annotations

import os
import socket
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import aiomysql
import pytest
from atlas_report.connections import (
    ConnectionSpec,
    DbError,
    DbErrorKind,
    DbKind,
    SslMode,
    StarRocksDialect,
)

HOST, _, PORT = os.environ.get("ATLAS_TEST_STARROCKS", "127.0.0.1:19030").partition(":")
ROOT_PASSWORD = os.environ.get("ATLAS_TEST_STARROCKS_PASSWORD", "root-test-1")
DB = "report_dialect_test"


def _reachable() -> bool:
    try:
        with socket.create_connection((HOST, int(PORT)), timeout=1):
            return True
    except OSError:
        return False


pytestmark = pytest.mark.skipif(not _reachable(), reason=f"没有测试用的 StarRocks（{HOST}:{PORT}）")


@pytest.fixture
async def spec() -> AsyncIterator[ConnectionSpec]:
    root = await aiomysql.connect(
        host=HOST, port=int(PORT), user="root", password=ROOT_PASSWORD, autocommit=True
    )
    async with root.cursor() as cur:
        # 逐个：一次只收一条语句
        for sql in (
            f"DROP DATABASE IF EXISTS {DB} FORCE",
            f"CREATE DATABASE {DB}",
            f"CREATE TABLE {DB}.base (d DATE, t DATETIME, name STRING, n BIGINT, "
            "amount DECIMAL(38, 6)) DUPLICATE KEY(d) DISTRIBUTED BY HASH(d) BUCKETS 1 "
            "PROPERTIES ('replication_num' = '1')",
            f"INSERT INTO {DB}.base VALUES ('2026-01-05', '2026-01-05 08:00:00', '甲%', 3, 1.5), "
            "('2026-01-11', '2026-01-11 08:00:00', '乙', 1, 2.5), "
            "('2026-01-12', '2026-01-12 08:00:00', '乙', 2, 3)",
            f"CREATE VIEW {DB}.v_day (d COMMENT '日期', t, name COMMENT '姓名', n, "
            "amount COMMENT '费用（元）') COMMENT '日汇总' "
            f"AS SELECT d, t, name, n, amount FROM {DB}.base",
            "DROP USER IF EXISTS report_dialect_ro",
            "CREATE USER report_dialect_ro IDENTIFIED BY 'ro-1'",
            f"GRANT SELECT ON VIEW {DB}.v_day TO USER report_dialect_ro",
        ):
            await cur.execute(sql)
        yield ConnectionSpec(
            DbKind.STARROCKS, HOST, int(PORT), DB, None, SslMode.DISABLE, "report_dialect_ro"
        )
        await cur.execute(f"DROP DATABASE IF EXISTS {DB} FORCE")
        await cur.execute("DROP USER IF EXISTS report_dialect_ro")
    root.close()


async def test_reads_comments_types_and_grants(spec: ConnectionSpec) -> None:
    dialect = StarRocksDialect()
    async with await dialect.connect(HOST, spec, "ro-1", timeout=5) as s:
        assert (await dialect.version(s)).startswith("StarRocks 4.")
        # 只看得到授权过的
        (table,) = await dialect.tables(s, spec)
        assert (table.name, table.comment) == ("v_day", "日汇总")
        cols = {c.name: c for c in await dialect.columns(s, spec, "v_day")}
        assert (cols["amount"].comment, cols["d"].comment) == ("费用（元）", "日期")
        assert cols["amount"].db_type.startswith("decimal")
        assert await dialect.can_write(s, spec) is False
    root = ConnectionSpec(DbKind.STARROCKS, spec.host, spec.port, DB, None, SslMode.DISABLE, "root")
    async with await dialect.connect(HOST, root, ROOT_PASSWORD, timeout=5) as s:
        assert await dialect.can_write(s, root) is True


async def test_write_privileges_are_found_through_roles(spec: ConnectionSpec) -> None:
    """平台给报表账号的角色只用来分资源，里面没有权限，不能因此提醒「这个账号能写」。"""
    dialect = StarRocksDialect()
    root = ConnectionSpec(DbKind.STARROCKS, spec.host, spec.port, DB, None, SslMode.DISABLE, "root")

    async def can_write() -> bool:
        async with await dialect.connect(HOST, spec, "ro-1", timeout=5) as s:
            return await dialect.can_write(s, spec)

    async with await dialect.connect(HOST, root, ROOT_PASSWORD, timeout=5) as admin:

        async def run(*statements: str) -> None:
            for sql in statements:  # 逐个：建角色、授权有先后
                await admin.fetch(sql, ())

        await run("CREATE ROLE rd_outer", "CREATE ROLE rd_inner")
        try:
            await run("GRANT rd_outer TO USER report_dialect_ro")
            assert await can_write() is False
            await run(
                f"GRANT INSERT ON ALL TABLES IN DATABASE {DB} TO ROLE rd_inner",
                "GRANT rd_inner TO ROLE rd_outer",
            )
            assert await can_write() is True
        finally:
            await run("DROP ROLE rd_outer", "DROP ROLE rd_inner")


@pytest.mark.parametrize(
    ("grain", "expected"),
    [
        ("day", ["2026-01-05", "2026-01-11", "2026-01-12"]),
        ("week", ["2026-01-05", "2026-01-12"]),
        ("month", ["2026-01"]),
        ("quarter", ["2026-Q1"]),
        ("year", ["2026"]),
    ],
)
async def test_time_buckets(spec: ConnectionSpec, grain: str, expected: list[str]) -> None:
    dialect = StarRocksDialect()
    async with await dialect.connect(HOST, spec, "ro-1", timeout=5) as s:
        # 逐个：日期列和时刻列
        for col in ("d", "t"):
            w = dialect.writer()
            bucket = w.time_bucket(w.quote(col), grain)
            rows = await dialect.run(
                s, f"SELECT DISTINCT {bucket} FROM {dialect.table_ref(spec, 'v_day')} ORDER BY 1",
                w.params, timeout_s=30,
            )  # fmt: skip
            assert [r[0] for r in rows.rows] == expected


async def test_params_and_errors(spec: ConnectionSpec) -> None:
    dialect = StarRocksDialect()

    async def run(s: Any, sql: str, params: list[Any]) -> list[tuple[Any, ...]]:
        return (await dialect.run(s, sql, params, timeout_s=30)).rows

    async with await dialect.connect(HOST, spec, "ro-1", timeout=5) as s:
        w = dialect.writer()
        names = ["甲%", "x' OR '1'='1"]
        sql = (
            f"SELECT {w.to_float('SUM(amount)')} / SUM(n) FROM v_day "
            f"WHERE {w.in_values('name', names)} "
            f"AND d >= {w.date_param(date(2026, 1, 1))}"
        )
        assert await run(s, sql, w.params) == [(0.5,)]
        with pytest.raises(DbError) as lost:
            await run(s, "SELECT nope FROM v_day", [])
        assert (lost.value.kind, lost.value.column) == (DbErrorKind.MISSING_COLUMN, "nope")
        with pytest.raises(DbError) as gone:
            await run(s, "SELECT 1 FROM v_gone", [])
        assert gone.value.kind is DbErrorKind.MISSING_TABLE
        with pytest.raises(DbError) as slow:
            await dialect.run(s, "SELECT SLEEP(5) FROM v_day", [], timeout_s=1)
        assert slow.value.kind is DbErrorKind.TIMEOUT
    # 逐个：密码不对、库不在
    for change, kind in (
        (("wrong", DB), DbErrorKind.AUTH_FAILED),
        (("ro-1", "no_such_db"), DbErrorKind.NO_DATABASE),
    ):
        password, database = change
        bad = ConnectionSpec(
            DbKind.STARROCKS, HOST, spec.port, database, None, SslMode.DISABLE, spec.account
        )
        with pytest.raises(DbError) as refused:
            async with await dialect.connect(HOST, bad, password, timeout=5):
                pass
        assert refused.value.kind is kind
