"""导出清单库：声明不合规当场报错；建视图、写说明、写清单；检查能发现对不上的地方。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest
import sqlalchemy as sa
from atlas_dataexport import (
    ExportColumn,
    ExportView,
    OnMissing,
    ReadMode,
    check,
    column_comment,
    drop,
    publish,
    run_migrations,
    split_comment,
)
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

TEST_DB = "atlas_dataexport_test"
_BASE = "postgresql+asyncpg://atlas:atlas@localhost:5433"

CALLS = ExportView(
    name="call",
    title="调用记录",
    description="一次调用一行",
    source="t_call",
    primary_key=("call_uuid",),
    read_mode=ReadMode.APPEND,
    time_column="started_at",
    on_missing=OnMissing.KEEP,
    columns=(
        ExportColumn("tenant_uuid", "企业编号"),
        ExportColumn("call_uuid", "调用编号"),
        ExportColumn("started_at", "开始时间"),
        ExportColumn("cost", "费用", unit="元", expr="price * 2"),
    ),
)


@pytest.fixture
async def engine() -> Iterator[AsyncEngine]:
    admin = create_async_engine(f"{_BASE}/postgres", isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        found = await conn.scalar(
            sa.text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": TEST_DB}
        )
        if not found:
            await conn.exec_driver_sql(f"CREATE DATABASE {TEST_DB}")
    await admin.dispose()
    engine = create_async_engine(f"{_BASE}/{TEST_DB}")
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA IF EXISTS export CASCADE")
        await conn.exec_driver_sql("DROP TABLE IF EXISTS t_call")
        await conn.exec_driver_sql(
            "CREATE TABLE t_call (tenant_uuid uuid, call_uuid uuid, started_at timestamptz,"
            " price numeric(18,6), body text)"
        )
    yield engine
    await engine.dispose()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"columns": CALLS.columns[1:]}, "tenant_uuid"),
        ({"primary_key": ("nope",)}, "主键"),
        ({"time_column": None}, "time_column"),
        ({"read_mode": ReadMode.SNAPSHOT}, "time_column"),
        ({"columns": (*CALLS.columns, CALLS.columns[0])}, "重复"),
        ({"name": "Bad Name"}, "不合规"),
        ({"description": " "}, "说明"),
    ],
)
def test_bad_declarations_are_rejected(change: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        replace(CALLS, **change)


def test_comment_round_trip() -> None:
    assert column_comment("费用", "元") == "费用（元）"
    assert split_comment("费用（元）") == ("费用", "元")
    assert split_comment("企业编号") == ("企业编号", None)


async def test_publish_writes_views_comments_and_manifest(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.run_sync(publish, [CALLS])
        # 声明没变：不重建；变了：整个换掉
        assert await conn.run_sync(publish, [CALLS]) is False
        free = replace(CALLS, columns=(*CALLS.columns[:3], replace(CALLS.columns[3], expr="0")))
        assert await conn.run_sync(publish, [free]) is True
        assert await conn.run_sync(publish, [CALLS]) is True
        row = (await conn.exec_driver_sql("SELECT * FROM export.manifest")).mappings().one()
        assert dict(row) == {
            "view_name": "call",
            "title": "调用记录",
            "description": "一次调用一行",
            "primary_key": "call_uuid",
            "read_mode": "append",
            "time_column": "started_at",
            "on_missing": "keep",
        }
        assert await conn.run_sync(check, [CALLS]) == []
        cols = (await conn.exec_driver_sql("SELECT * FROM export.call")).keys()
        assert list(cols) == ["tenant_uuid", "call_uuid", "started_at", "cost"]


async def test_check_reports_drift(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        assert await conn.run_sync(check, [CALLS]) == ["没有导出清单 export.manifest"]
        await conn.run_sync(publish, [replace(CALLS, columns=CALLS.columns[:3])])
        problems = await conn.run_sync(check, [CALLS])
        assert len(problems) == 1 and "cost" in problems[0]
        await conn.run_sync(drop)
        left = await conn.exec_driver_sql(
            "SELECT count(*) FROM information_schema.views WHERE table_schema = 'export'"
        )
        assert left.scalar() == 0


class _Alembic:
    """alembic 的 context 替身：版本从 start 走到 end，中间改一次被视图用到的列。"""

    def __init__(self, conn: sa.Connection, start: str, end: str) -> None:
        self.conn, self.current, self.end = conn, start, end

    def get_head_revision(self) -> str:
        return "head"

    def get_revision_argument(self) -> str:
        return self.end

    def get_context(self) -> _Alembic:
        return self

    def get_current_revision(self) -> str:
        return self.current

    def run_migrations(self) -> None:
        if self.current != self.end:
            self.conn.exec_driver_sql("ALTER TABLE t_call ALTER price TYPE numeric(20,8)")
        self.current = self.end


def _views(conn: sa.Connection) -> set[str]:
    rows = conn.exec_driver_sql(
        "SELECT table_name FROM information_schema.views WHERE table_schema = 'export'"
    )
    return set(rows.scalars())


async def test_migrations_can_change_exported_columns(engine: AsyncEngine) -> None:
    def steps(conn: sa.Connection) -> None:
        publish(conn, [CALLS])
        # 没有迁移、声明没变：视图原样留着
        before = conn.exec_driver_sql("SELECT 'export.call'::regclass::oid").scalar()
        run_migrations(_Alembic(conn, "head", "head"), conn, [CALLS])
        assert conn.exec_driver_sql("SELECT 'export.call'::regclass::oid").scalar() == before
        # 有迁移：先撤后建，被视图用到的列能改
        run_migrations(_Alembic(conn, "old", "head"), conn, [CALLS])
        assert _views(conn) == {"call", "manifest"}
        # 回退到中间版本：不建
        run_migrations(_Alembic(conn, "head", "old"), conn, [CALLS])
        assert _views(conn) == set()

    async with engine.begin() as conn:
        await conn.run_sync(steps)
