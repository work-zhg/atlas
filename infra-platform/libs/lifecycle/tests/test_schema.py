"""迁移与启动前检查：几个副本同时迁移只跑一遍；库比代码旧不启动，比代码新照常启动。

★ 独立测试库 atlas_lifecycle_test：迁移脚本是测试现写的，每个用例从空库开始。
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from atlas_lifecycle import EmbeddedSchema, SchemaBehind, ServiceSchema
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

TEST_DB = "atlas_lifecycle_test"
_SERVER = "postgresql+asyncpg://atlas:atlas@localhost:5433"
URL = f"{_SERVER}/{TEST_DB}"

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


async def _sql(url: str, *statements: str) -> Any:
    engine = create_async_engine(url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            result = None
            for s in statements:
                result = await conn.execute(text(s))
            return result.scalar() if result is not None and result.returns_rows else None
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
def _database() -> Iterator[None]:
    exists = asyncio.run(
        _sql(f"{_SERVER}/postgres", f"SELECT 1 FROM pg_database WHERE datname = '{TEST_DB}'")
    )
    if not exists:
        asyncio.run(_sql(f"{_SERVER}/postgres", f"CREATE DATABASE {TEST_DB}"))
    asyncio.run(_sql(URL, "DROP SCHEMA public CASCADE", "CREATE SCHEMA public"))
    yield


@pytest.fixture
def schema(tmp_path: Path) -> ServiceSchema:
    """第一步故意慢（建表后睡一会儿）：没有锁的话，几个副本一定会撞在一起。"""
    own = _scripts(
        tmp_path / "own",
        _SERVICE_ENV,
        {
            "s1": _revision("s1", None, "CREATE TABLE a (id int)"),
            "s2": _revision("s2", "s1", "SELECT pg_sleep(0.3)"),
            "s3": _revision("s3", "s2", "CREATE TABLE b (id int)"),
        },
    )
    lib = _scripts(
        tmp_path / "lib",
        _EMBEDDED_ENV,
        {"e1": _revision("e1", None, "CREATE TABLE lib_table (id int)")},
    )
    return ServiceSchema(own, (EmbeddedSchema(lib, "lib_version"),))


_REPLICA = """
import sys
from pathlib import Path
from atlas_lifecycle import EmbeddedSchema, ServiceSchema
ServiceSchema(Path(sys.argv[1]), (EmbeddedSchema(Path(sys.argv[2]), "lib_version"),)).migrate(
    sys.argv[3]
)
"""


def test_replicas_migrating_at_the_same_time_run_it_once(schema: ServiceSchema) -> None:
    args = [str(schema.scripts), str(schema.embedded[0].scripts), URL]

    def replica(_: int) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-c", _REPLICA, *args], capture_output=True, text=True, timeout=60
        )

    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        done = list(pool.map(replica, range(4)))
    assert [d.returncode for d in done] == [0] * 4, "\n".join(d.stderr[-800:] for d in done)
    schema.require_current(URL)
    assert asyncio.run(_sql(URL, "SELECT version_num FROM lib_version")) == "e1"


def test_what_runs_after_the_tables_is_inside_the_lock(schema: ServiceSchema) -> None:
    held: list[Any] = []

    async def after(engine: AsyncEngine) -> None:
        async with engine.connect() as conn:  # 迁移用的那个账号：表都建好了
            assert await conn.scalar(text("SELECT version_num FROM lib_version")) == "e1"
        held.append(
            await _sql(URL, "SELECT pg_try_advisory_lock(hashtextextended('atlas:migrate', 0))")
        )

    schema.migrate(URL, after=after)
    assert held == [False]
    free = _sql(URL, "SELECT pg_try_advisory_lock(hashtextextended('atlas:migrate', 0))")
    assert asyncio.run(free) is True, "迁移完锁要放开"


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
    asyncio.run(_sql(URL, "UPDATE alembic_version SET version_num = 's9_from_the_future'"))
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
