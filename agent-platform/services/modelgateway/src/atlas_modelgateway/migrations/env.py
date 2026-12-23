"""模型网关库的 alembic 环境。

★ 版本表 alembic_version 在 atlas_modelgateway 库里，与其它服务的库互不干扰。
★ URL 只有一个来源：GatewaySettings。
"""

from __future__ import annotations

import asyncio

from alembic import context
from atlas_dataexport import run_migrations
from atlas_modelgateway.db.models import Base
from atlas_modelgateway.exports import EXPORTS
from atlas_modelgateway.settings import get_settings
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

target_metadata = Base.metadata


def _url() -> str:
    return context.config.get_main_option("sqlalchemy.url") or get_settings().database_url


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        # 导出视图包在迁移外面：先撤、跑完照 exports.py 建回来
        run_migrations(context, connection, EXPORTS)


async def run_migrations_online() -> None:
    engine = create_async_engine(_url(), poolclass=NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(_run)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
