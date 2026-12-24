from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from atlas_agent.db import models  # noqa: F401  —— 触发所有表注册到 metadata
from atlas_agent.db.base import Base
from atlas_agent.exports import EXPORTS
from atlas_agent.settings import get_settings
from atlas_dataexport import run_migrations
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, async_engine_from_config
from sqlalchemy.pool import NullPool

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# 迁移时由 ServiceSchema 给（带着迁移用的账号）；直接跑 alembic 时用 Settings 里的。
# alembic.ini 里不写
if not config.get_main_option("sqlalchemy.url"):
    config.set_main_option("sqlalchemy.url", get_settings().database_url)


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        # 导出视图包在迁移外面：先撤、跑完照 exports.py 建回来
        run_migrations(context, connection, EXPORTS)


async def run_migrations_online() -> None:
    engine: AsyncEngine = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=NullPool,
    )
    async with engine.connect() as connection:
        await connection.run_sync(_do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
