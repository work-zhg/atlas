"""分析库访问：连真的 StarRocks，把每条语句都跑一遍。

★ 最要紧的是 test_isolation：用甲的账号去读乙的库、平台的库，必须全部被拒绝。整套隔离都靠它。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest
from atlas_dataplatform.warehouse import (
    ColumnSpec,
    FixedAccounts,
    LoadState,
    ReaderLimits,
    Span,
    Staging,
    StarRocksWarehouse,
    TableSpec,
    ViewSpec,
    WarehouseAccount,
    WarehouseError,
    WarehouseErrorKind,
    WarehouseRole,
    Zone,
)
from atlas_dataplatform.warehouse.client import WarehouseClient
from atlas_dataplatform.warehouse.roles import ResourceGroups, bootstrap
from conftest import SR_ROOT_PASSWORD, starrocks_address

pytestmark = pytest.mark.starrocks

A = UUID("0193aaaa-0000-7000-8000-000000000001")
B = UUID("0193bbbb-0000-7000-8000-000000000002")
D = date(2026, 12, 22)

CALLS = TableSpec(
    zone=Zone.MODELED,
    name="t_calls",
    comment="调用（测试）",
    date_column="biz_date",
    columns=(
        ColumnSpec("biz_date", "DATE", "业务日期"),
        ColumnSpec("tenant_uuid", "VARCHAR(36)", "企业编号"),
        ColumnSpec("call_uuid", "VARCHAR(36)", "调用编号"),
        ColumnSpec("cost", "DECIMAL(38,6)", "费用（元）"),
    ),
)


@pytest.fixture
async def accounts() -> dict[WarehouseRole, WarehouseAccount]:
    return dict(await bootstrap(*starrocks_address(), SR_ROOT_PASSWORD))


@pytest.fixture
async def client(accounts: dict[WarehouseRole, WarehouseAccount]) -> AsyncIterator[WarehouseClient]:
    db = WarehouseClient(*starrocks_address(), FixedAccounts(accounts))
    await db.execute(WarehouseRole.ADMIN, f"DROP TABLE IF EXISTS {CALLS.ref} FORCE")
    yield db
    await db.aclose()


@pytest.fixture
def warehouse(client: WarehouseClient) -> StarRocksWarehouse:
    return StarRocksWarehouse(client)


def rows_sql(*rows: tuple[str, str, str]) -> str:
    return " UNION ALL ".join(
        f"SELECT '{D}', '{tenant}', '{call}', {cost}" for tenant, call, cost in rows
    )


async def _load(
    warehouse: StarRocksWarehouse, attempt: str, *rows: tuple[str, str, str]
) -> Staging:
    staging = Staging(CALLS, D, f"tp_20261222_{attempt}")
    await warehouse.ensure(CALLS)
    await warehouse.add_temp(staging)
    await warehouse.insert(staging, rows_sql(*rows), f"run_{attempt}")
    return staging


def _reader(account: str, password: str) -> WarehouseClient:
    return WarehouseClient(
        *starrocks_address(),
        FixedAccounts({WarehouseRole.TRANSFORM: WarehouseAccount(account, password)}),
    )


async def test_stage_check_swap(warehouse: StarRocksWarehouse, client: WarehouseClient) -> None:
    from uuid import uuid4

    tag = uuid4().hex[:8]
    s = await _load(warehouse, f"{tag}_a1", (str(A), "c1", "1.25"), (str(B), "c2", "2.5"))
    live = s.table, D
    from atlas_dataplatform.warehouse import Slice

    assert await warehouse.rows(Slice(*live)) == 0, "换上去之前读的人看不到"
    assert await warehouse.rows(s.slice) == 2
    assert await warehouse.total(s.slice, "cost") == Decimal("3.75")
    assert await warehouse.missing(s.slice, ["tenant_uuid", "biz_date"]) == 0
    assert await warehouse.duplicates(s.slice, ["tenant_uuid", "call_uuid"]) == 0
    assert await warehouse.exists(s)
    await warehouse.replace(s)
    assert not await warehouse.exists(s)
    assert await warehouse.rows(Slice(*live)) == 2
    status = await warehouse.status(f"run_{tag}_a1")
    assert (status.state, status.rows) == (LoadState.FINISHED, 2)
    assert (await warehouse.status("run_nope")).state is LoadState.UNKNOWN

    # 重跑：写重的、没有企业编号的都查得出来；没换上去之前线上还是上一版
    s2 = await _load(
        warehouse, f"{tag}_a2", (str(A), "c1", "1"), (str(A), "c1", "1"), ("", "c3", "1")
    )
    assert await warehouse.duplicates(s2.slice, ["tenant_uuid", "call_uuid"]) == 1
    assert await warehouse.missing(s2.slice, ["tenant_uuid"]) == 1
    # 新一次尝试开块时，上一次的块被丢掉
    s3 = Staging(CALLS, D, f"tp_20261222_{tag}_a3")
    await warehouse.add_temp(s3)
    assert await warehouse.temps(CALLS) == [s3.name]
    with pytest.raises(WarehouseError) as late:
        await warehouse.insert(s2, rows_sql((str(A), "c9", "1")), f"run_{tag}_a2b")
    assert late.value.kind is WarehouseErrorKind.REJECTED, "上一次尝试写不进来了"
    await warehouse.drop_temp(s3)
    assert await warehouse.rows(Slice(*live)) == 2

    await warehouse.delete_tenant_rows(CALLS, B)
    assert await warehouse.rows(Slice(*live)) == 1
    await warehouse.drop_dates(CALLS, [D])
    assert await client.scalar(WarehouseRole.TRANSFORM, f"SELECT COUNT(*) FROM {CALLS.ref}") == 0


async def test_same_label_counts_once(warehouse: StarRocksWarehouse) -> None:
    from uuid import uuid4

    tag = uuid4().hex[:8]
    s = await _load(warehouse, f"{tag}_a1", (str(A), "c1", "1"))
    with pytest.raises(WarehouseError):
        await warehouse.insert(s, rows_sql((str(A), "c1", "1")), f"run_{tag}_a1")
    assert await warehouse.rows(s.slice) == 1


async def test_ensure_adds_new_columns(
    warehouse: StarRocksWarehouse, client: WarehouseClient
) -> None:
    from dataclasses import replace

    await warehouse.ensure(CALLS)
    wider = replace(CALLS, columns=(*CALLS.columns, ColumnSpec("model", "STRING", "模型")))
    await warehouse.ensure(wider)
    await warehouse.ensure(wider)
    names = {r["Field"] for r in await client.query(WarehouseRole.TRANSFORM, f"DESC {CALLS.ref}")}
    assert names == {"biz_date", "tenant_uuid", "call_uuid", "cost", "model"}


async def test_whole_table_swap(warehouse: StarRocksWarehouse, client: WarehouseClient) -> None:
    from uuid import uuid4

    from atlas_dataplatform.warehouse import Slice

    tag = uuid4().hex[:8]
    seen = TableSpec(
        zone=Zone.MODELED,
        name="t_seen",
        comment="见过的（测试）",
        date_column="first_seen_on",
        span=Span.WHOLE,
        columns=(
            ColumnSpec("tenant_uuid", "VARCHAR(36)", "企业编号"),
            ColumnSpec("thread_uuid", "VARCHAR(36)", "会话编号"),
            ColumnSpec("first_seen_on", "DATE", "第一次见到"),
        ),
    )
    await client.execute(WarehouseRole.ADMIN, f"DROP TABLE IF EXISTS {seen.ref} FORCE")
    # 逐个：每一轮在上一轮的结果上累加
    for n in (1, 2):
        await warehouse.ensure(seen)
        s = Staging(seen, D, f"tp_all_{tag}_a{n}")
        await warehouse.add_temp(s)
        await warehouse.insert(
            s,
            f"SELECT tenant_uuid, thread_uuid, first_seen_on FROM {seen.ref} "
            f"UNION ALL SELECT '{A}', 't{n}', '2026-12-2{n}'",
            f"seen_{tag}_{n}",
        )
        await warehouse.replace(s)
    assert await warehouse.rows(Slice(seen, D)) == 2


async def test_roles_only_reach_their_own_zone(
    warehouse: StarRocksWarehouse, client: WarehouseClient
) -> None:
    from uuid import uuid4

    if not await _exists(client):
        await _load(warehouse, f"{uuid4().hex[:8]}_a1", (str(A), "c1", "1"))
    # 同步账号读不到加工结果
    with pytest.raises(WarehouseError) as denied:
        await client.query(WarehouseRole.SYNC, f"SELECT * FROM {CALLS.ref}")
    assert denied.value.kind is WarehouseErrorKind.AUTH
    # 加工账号动不了原始库、建不了账号
    for sql in ("CREATE TABLE ods.x (a INT) DUPLICATE KEY(a)", "CREATE USER hacker"):
        with pytest.raises(WarehouseError):
            await client.query(WarehouseRole.TRANSFORM, sql)


async def _exists(client: WarehouseClient) -> bool:
    return bool(
        await client.scalar(
            WarehouseRole.ADMIN,
            "SELECT COUNT(*) FROM information_schema.tables WHERE TABLE_NAME = 't_calls'",
        )
    )


async def test_report_queries_outweigh_the_pipeline(client: WarehouseClient) -> None:
    groups = ResourceGroups(client)

    async def weights() -> dict[str, int]:
        rows = await client.query(WarehouseRole.ADMIN, "SHOW RESOURCE GROUPS ALL")
        return {str(r["name"]): int(str(r["cpu_weight_percent"] or 0)) for r in rows}

    # 权重、专用的核来回换都行
    # 逐个：同一个资源组先后改几次
    for cores in (0, 1, 0):
        await groups.ensure(
            report_cores=cores, pipeline_percent=25, query_mem_mb=512, query_cpu_s=30
        )
        got = await weights()
        assert got["rg_pipeline"] == 25
        assert got["rg_report"] == (0 if cores else 100)


async def test_isolation(warehouse: StarRocksWarehouse, client: WarehouseClient) -> None:
    from uuid import uuid4

    tag = uuid4().hex[:8]
    s = await _load(warehouse, f"{tag}_iso", (str(A), "c1", "1"), (str(B), "c2", "2"))
    await warehouse.replace(s)
    cols = tuple(c for c in CALLS.columns if c.name != "biz_date")
    names = ", ".join(c.name for c in cols)
    # 逐个：两个企业，各建一套出口
    for db, account, tenant in (("mart_ta", "rpt_ta", A), ("mart_tb", "rpt_tb", B)):
        await warehouse.create_database(db)
        view = ViewSpec(
            "calls", "调用", cols, f"SELECT {names} FROM {CALLS.ref} WHERE tenant_uuid = '{tenant}'"
        )
        await warehouse.replace_views(db, [view])
        await warehouse.replace_views(db, [view])
        await warehouse.upsert_reader(account, f"pw-{account}", db, ReaderLimits(5))
    await ResourceGroups(client).ensure(
        report_cores=0, pipeline_percent=25, query_mem_mb=512, query_cpu_s=30
    )

    mine = _reader("rpt_ta", "pw-rpt_ta")
    role = WarehouseRole.TRANSFORM
    try:
        got = await mine.query(role, "SELECT tenant_uuid, cost FROM mart_ta.calls")
        assert [r["tenant_uuid"] for r in got] == [str(A)]
        dbs = {next(iter(r.values())) for r in await mine.query(role, "SHOW DATABASES")}
        assert dbs == {"information_schema", "mart_ta"}
        comments = await mine.query(
            role,
            "SELECT COLUMN_NAME AS n, COLUMN_COMMENT AS c FROM information_schema.columns "
            "WHERE TABLE_SCHEMA = 'mart_ta'",
        )
        assert {r["n"]: r["c"] for r in comments}["cost"] == "费用（元）"
        for sql in (
            "SELECT * FROM mart_tb.calls",
            f"SELECT * FROM {CALLS.ref}",
            f"SELECT COUNT(*) FROM {CALLS.ref}",
            f"EXPLAIN SELECT * FROM {CALLS.ref}",
            f"CREATE VIEW mart_ta.x AS SELECT * FROM {CALLS.ref}",
            f"ALTER VIEW mart_ta.calls AS SELECT * FROM {CALLS.ref}",
            f"INSERT INTO {CALLS.ref} SELECT * FROM {CALLS.ref}",
            "GRANT SELECT ON ALL TABLES IN ALL DATABASES TO USER rpt_ta",
            "SET ROLE db_admin",
            "EXECUTE AS root WITH NO REVERT",
            "CREATE DATABASE hack",
            "SHOW GRANTS FOR rpt_tb",
            "SELECT * FROM FILES('path' = 'file:///etc/passwd', 'format' = 'csv')",
        ):
            with pytest.raises(WarehouseError):
                await mine.query(role, sql)
    finally:
        await mine.aclose()

    # 库里多了一张视图，不用再授权
    extra = ViewSpec(
        "more", "更多", cols[:1], f"SELECT tenant_uuid FROM {CALLS.ref} WHERE tenant_uuid = '{A}'"
    )
    await warehouse.replace_views("mart_ta", [extra])
    again = _reader("rpt_ta", "pw-rpt_ta")
    try:
        assert len(await again.query(role, "SELECT * FROM mart_ta.more")) == 1
        with pytest.raises(WarehouseError):
            await again.query(role, "SELECT * FROM mart_ta.calls")
        await warehouse.drop_reader("rpt_ta")
        with pytest.raises(WarehouseError):
            await again.query(role, "SELECT * FROM mart_ta.more")
    finally:
        await again.aclose()
    # 逐个：收掉两个企业的出口
    for db, account in (("mart_ta", "rpt_ta"), ("mart_tb", "rpt_tb")):
        await warehouse.drop_reader(account)
        await warehouse.drop_database(db)
