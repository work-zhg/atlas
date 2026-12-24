"""迁移与启动前检查：几个副本同时迁移只跑一遍；库比代码旧不启动，比代码新照常启动。

★ 不连数据库：alembic 照常跑，版本表和库级锁在内存里（infra-platform/testing/mock_pg.py），
  迁移脚本是测试现写的，执行过的语句记下来看。
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import time
from pathlib import Path
from typing import Any

import mock_pg
import pytest
from atlas_lifecycle import EmbeddedSchema, SchemaBehind, ServiceSchema
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

URL = mock_pg.URL
CREATE_A = "CREATE TABLE a (id int)"
CREATE_B = "CREATE TABLE b (id int)"
CREATE_LIB = "CREATE TABLE lib_table (id int)"
SLEEP = "SELECT pg_sleep(0.3)"

_SERVICE_ENV = """
import asyncio
from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

def run(connection):
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()

async def main():
    engine = create_async_engine(
        context.config.get_main_option("sqlalchemy.url"), poolclass=NullPool
    )
    async with engine.connect() as connection:
        await connection.run_sync(run)
    await engine.dispose()

asyncio.run(main())
"""
_EMBEDDED_ENV = """
from alembic import context
a = context.config.attributes
context.configure(connection=a["connection"], version_table=a["version_table"])
with context.begin_transaction():
    context.run_migrations()
"""


def _revision(name: str, down: str | None, statement: str) -> str:
    return (
        f"from alembic import op\nrevision = {name!r}\ndown_revision = {down!r}\n"
        f"def upgrade():\n    op.execute({statement!r})\n"
    )


def _scripts(root: Path, env: str, revisions: dict[str, str]) -> Path:
    versions = root / "versions"
    versions.mkdir(parents=True)
    (root / "env.py").write_text(env)
    for name, body in revisions.items():
        (versions / f"{name}.py").write_text(body)
    return root


#: 迁移脚本执行过的语句，按先后
ran: list[str] = []


@pytest.fixture(autouse=True)
def _database() -> None:
    """空库：迁移语句记到 ran 里，版本表在内存里。"""
    ran.clear()

    def record(statement: str) -> None:
        def answer(_params: dict[str, Any]) -> tuple[list[str], list[Any]]:
            ran.append(statement)
            time.sleep(0.1 if "pg_sleep" in statement else 0)
            return [], []

        mock_pg.on_sql(statement, answer)

    for statement in (CREATE_A, SLEEP, CREATE_B, CREATE_LIB):
        record(statement)
    for table in ("alembic_version", "lib_version"):
        for name in (f'"{table}"', table):
            mock_pg.on_sql(
                f"SELECT version_num FROM {name}",
                lambda _params, table=table: (["version_num"], [(_version(table),)]),
            )


def _version(table: str) -> str | None:
    found = mock_pg.rows(table)
    return found[0]["version_num"] if found else None


async def _try_lock() -> bool:
    """另一条连接现在拿不拿得到迁移的锁。"""
    engine = create_async_engine(URL, poolclass=NullPool)
    async with engine.connect() as conn:
        return await conn.scalar(
            text("SELECT pg_try_advisory_lock(hashtextextended('atlas:migrate', 0))")
        )


@pytest.fixture
def schema(tmp_path: Path) -> ServiceSchema:
    """第一步故意慢（建表后睡一会儿）：没有锁的话，几个副本一定会撞在一起。"""
    own = _scripts(
        tmp_path / "own",
        _SERVICE_ENV,
        {
            "s1": _revision("s1", None, CREATE_A),
            "s2": _revision("s2", "s1", SLEEP),
            "s3": _revision("s3", "s2", CREATE_B),
        },
    )
    lib = _scripts(
        tmp_path / "lib",
        _EMBEDDED_ENV,
        {"e1": _revision("e1", None, CREATE_LIB)},
    )
    return ServiceSchema(own, (EmbeddedSchema(lib, "lib_version"),))


def test_replicas_migrating_at_the_same_time_run_it_once(schema: ServiceSchema) -> None:
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: schema.migrate(URL), range(4)))
    assert ran == [CREATE_A, SLEEP, CREATE_B, CREATE_LIB]
    schema.require_current(URL)
    assert _version("lib_version") == "e1"


def test_what_runs_after_the_tables_is_inside_the_lock(schema: ServiceSchema) -> None:
    held: list[Any] = []

    async def after(engine: AsyncEngine) -> None:
        async with engine.connect() as conn:  # 迁移用的那个账号：表都建好了
            assert await conn.scalar(text("SELECT version_num FROM lib_version")) == "e1"
        held.append(await _try_lock())

    schema.migrate(URL, after=after)
    assert held == [False]
    assert asyncio.run(_try_lock()) is True, "迁移完锁要放开"


def test_refuses_to_start_on_an_older_schema(schema: ServiceSchema) -> None:
    with pytest.raises(SchemaBehind, match="空的"):
        schema.require_current(URL)
    schema.migrate(URL, "s1")
    with pytest.raises(SchemaBehind, match=r"s1.*s3"):
        schema.require_current(URL)
    schema.migrate(URL)
    schema.require_current(URL)


def test_an_embedded_library_behind_also_refuses(schema: ServiceSchema) -> None:
    ServiceSchema(schema.scripts).migrate(URL)
    with pytest.raises(SchemaBehind, match="e1"):
        schema.require_current(URL)


def test_starts_on_a_newer_schema(schema: ServiceSchema) -> None:
    """滚动发布时旧副本重启、回滚一版：库里的版本这一版代码不认识。"""
    schema.migrate(URL)
    mock_pg.table("alembic_version")[0]["version_num"] = "s9_from_the_future"
    schema.require_current(URL)


@pytest.mark.parametrize("table", ["alembic_version", "lib_version"])
def test_migrating_a_newer_schema_changes_nothing(schema: ServiceSchema, table: str) -> None:
    """自动退回上一版：旧镜像的迁移容器先跑，它不认识库现在的版本，也不能因此起不来。"""
    schema.migrate(URL)
    asyncio.run(_sql(URL, f"UPDATE {table} SET version_num = 's9_from_the_future'"))
    schema.migrate(URL)
    schema.require_current(URL)
    assert asyncio.run(_sql(URL, f"SELECT version_num FROM {table}")) == "s9_from_the_future"


async def test_can_be_checked_from_a_running_loop(schema: ServiceSchema) -> None:
    with pytest.raises(SchemaBehind):
        await schema.check(URL)
    with pytest.raises(SchemaBehind):
        schema.require_current(URL)
