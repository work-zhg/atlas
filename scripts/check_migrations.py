#!/usr/bin/env python3

from __future__ import annotations

import asyncio
import os
import re
import sys
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from typing import Any

import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from check_c4 import code_tables
from config_files import SERVICES, settings_class
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine
from sqlalchemy.pool import NullPool

_VERSIONS = "alembic_version"


async def _partitions(conn: AsyncConnection) -> list[str]:
    async def ensure(day: date) -> None:
        await conn.execute(sa.text("SELECT gw_call_partitions_ensure(:d, 2)"), {"d": day})

    async def drop(before: date) -> list[str]:
        rows = await conn.scalars(
            sa.text("SELECT * FROM gw_call_partitions_drop(:d)"), {"d": before}
        )
        return list(rows)

    today = datetime.now(UTC).date()
    await ensure(date(2020, 11, 30))
    await ensure(today)
    await ensure(today)
    problems = []
    if (dropped := await drop(date(2020, 12, 15))) != ["gw_model_call_202011"]:
        problems.append(f"只该删掉 2020 年 11 月的分区，实际删了 {dropped}")
    kept = f"gw_model_call_{today:%Y%m}"
    if [n for n in await drop(date(2999, 1, 1)) if n >= kept]:
        problems.append("本月的分区被删掉了")
    return problems


PROBES: dict[str, Callable[[AsyncConnection], Awaitable[list[str]]]] = {
    "modelgateway": _partitions,
}


def _differences(conn: sa.Connection, models: dict[str, sa.Table], built: set[str]) -> list[str]:
    names = {
        n
        for n in sa.inspect(conn).get_table_names()
        if _VERSIONS not in n and not _is_partition(conn, n)
    }
    built |= names
    problems = [f"表 {n}：代码里没有模型" for n in sorted(names - models.keys())]
    metadata = sa.MetaData()
    for name in names & models.keys():
        models[name].to_metadata(metadata)

    def ours(_: Any, name: str | None, kind: str, *__: Any) -> bool:
        return kind != "check_constraint" and (kind != "table" or name in metadata.tables)

    context = MigrationContext.configure(conn, opts={"compare_type": True, "include_object": ours})
    for found in compare_metadata(context, metadata):
        problems += [_said(d) for d in (found if isinstance(found, list) else [found])]
    for table in metadata.tables.values():
        problems += _checks(conn, table)
    return problems


def _checks(conn: sa.Connection, table: sa.Table) -> list[str]:
    prefix = re.compile(rf"^(ck_{re.escape(table.name)}_)+")
    formatted = conn.dialect.identifier_preparer.format_constraint
    built = {
        prefix.sub("", c["name"] or "") for c in sa.inspect(conn).get_check_constraints(table.name)
    }
    declared = {
        prefix.sub("", formatted(c) or "")
        for c in table.constraints
        if isinstance(c, sa.CheckConstraint)
    }
    return [f"表 {table.name}：检查约束 {n} 迁移没建" for n in sorted(declared - built)] + [
        f"表 {table.name}：检查约束 {n} 模型里没写" for n in sorted(built - declared)
    ]


def _is_partition(conn: sa.Connection, name: str) -> bool:
    return bool(
        conn.scalar(sa.text("SELECT relispartition FROM pg_class WHERE relname = :n"), {"n": name})
    )


def _said(diff: tuple[Any, ...]) -> str:
    kind, *rest = diff
    match kind:
        case "add_column":
            return f"表 {rest[1]}：迁移没建列 {rest[2].name}"
        case "remove_column":
            return f"表 {rest[1]}：迁移建了列 {rest[2].name}，模型里没有"
        case "modify_type":
            return f"表 {rest[1]}：列 {rest[2]} 迁移建成 {rest[4]!r}，模型是 {rest[5]!r}"
        case "modify_nullable":
            now = "能为空" if rest[4] else "不能为空"
            return f"表 {rest[1]}：列 {rest[2]} 迁移建成{now}，和模型相反"
        case "add_index" | "add_constraint" | "add_fk":
            return f"表 {rest[0].table.name}：迁移没建 {rest[0].name or rest[0]}"
        case "remove_index" | "remove_constraint" | "remove_fk":
            return f"表 {rest[0].table.name}：迁移建了 {rest[0].name}，模型里没有"
        case _:
            return f"{kind}：{rest}"


async def _check(
    name: str, admin: sa.URL, models: dict[str, sa.Table], built: set[str]
) -> list[str]:
    database = f"atlas_migrations_{name}"
    server = create_async_engine(admin, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    url = admin.set(database=database)
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        async with server.connect() as conn:
            await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{database}"'))
            await conn.execute(sa.text(f'CREATE DATABASE "{database}"'))
        prefix = settings_class(name).model_config.get("env_prefix", "")
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", f"atlas_{name}", "migrate",
            env={
                **os.environ,
                f"{prefix}DATABASE_URL": url.render_as_string(hide_password=False),
                f"{prefix}REDIS_URL": "redis://unused.invalid:6379/0",
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )  # fmt: skip
        output, _ = await process.communicate()
        if process.returncode:
            return ["迁移失败：\n" + output.decode()[-3000:]]
        async with engine.connect() as conn:
            problems = await conn.run_sync(_differences, models, built)
            if name in PROBES:
                problems += await PROBES[name](conn)
        return problems
    finally:
        await engine.dispose()
        async with server.connect() as conn:
            await conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'))
        await server.dispose()


async def main(only: list[str]) -> int:
    admin = sa.make_url(os.environ["ADMIN_DATABASE_URL"])
    names = [n for n in SERVICES if n != "accounts" and (not only or n in only)]
    models, built = code_tables(), set[str]()
    limit = asyncio.Semaphore(4)

    async def one(name: str) -> list[str]:
        async with limit:
            return await _check(name, admin, models, built)

    results = dict(zip(names, await asyncio.gather(*(one(n) for n in names)), strict=True))
    if not only and (missing := sorted(models.keys() - built)):
        results["（没有服务建出来）"] = [f"表 {n}" for n in missing]
    for where, problems in results.items():
        if problems:
            print(where, *(f"    {p}" for p in problems), sep="\n")
    count = sum(map(len, results.values()))
    print(f"{count} 处不对" if count else f"{len(names)} 个服务、{len(built)} 张表，迁移和模型一致")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
