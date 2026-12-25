from __future__ import annotations

import asyncio
import concurrent.futures
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

__all__ = ["EmbeddedSchema", "SchemaBehind", "ServiceSchema"]

logger = logging.getLogger(__name__)

_LOCK = "hashtextextended('atlas:migrate', 0)"
_VERSION_TABLE = "alembic_version"


class SchemaBehind(RuntimeError):
    pass


@dataclass(frozen=True)
class EmbeddedSchema:
    scripts: Path
    version_table: str

    def upgrade(self, connection: Connection, revision: str = "head") -> None:
        command.upgrade(self._config(connection), revision)

    def downgrade(self, connection: Connection, revision: str = "base") -> None:
        command.downgrade(self._config(connection), revision)

    def _config(self, connection: Connection) -> Config:
        cfg = Config()
        cfg.set_main_option("script_location", str(self.scripts))
        cfg.attributes["connection"] = connection
        cfg.attributes["version_table"] = self.version_table
        return cfg


@dataclass(frozen=True)
class ServiceSchema:
    scripts: Path | None
    embedded: tuple[EmbeddedSchema, ...] = ()

    def migrate(
        self,
        database_url: str,
        revision: str = "head",
        *,
        after: Callable[[AsyncEngine], Awaitable[None]] | None = None,
    ) -> None:
        asyncio.run(self._migrate(database_url, revision, after))

    async def _migrate(
        self,
        database_url: str,
        revision: str,
        after: Callable[[AsyncEngine], Awaitable[None]] | None,
    ) -> None:
        engine = create_async_engine(database_url, poolclass=NullPool)
        try:
            async with _Lock(engine):
                if self.scripts is not None:
                    cfg = Config()
                    cfg.set_main_option("script_location", str(self.scripts))
                    cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
                    if await self._ahead(engine, self.scripts, _VERSION_TABLE):
                        logger.warning("库的表结构比这一版代码新，不迁移（退回了上一版？）")
                    else:
                        await asyncio.to_thread(command.upgrade, cfg, revision)
                # 逐个：公共库的表就两三组，迁移一次才跑一遍；前一组升级完才看下一组
                for schema in self.embedded:
                    if not await self._ahead(engine, schema.scripts, schema.version_table):
                        async with engine.begin() as conn:
                            await conn.run_sync(schema.upgrade)
                if after is not None:
                    await after(engine)
        finally:
            await engine.dispose()

    @staticmethod
    async def _ahead(engine: AsyncEngine, scripts: Path, version_table: str) -> bool:
        async with engine.connect() as conn:
            current = await conn.run_sync(_current, version_table)
        return not _known(ScriptDirectory(str(scripts)), current)

    def require_current(self, database_url: str) -> None:
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            pool.submit(asyncio.run, self.check(database_url)).result()

    async def check(self, database_url: str) -> None:
        engine = create_async_engine(database_url, poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                for scripts, table in self._chains():
                    current = await conn.run_sync(_current, table)
                    _require(ScriptDirectory(str(scripts)), current)
        finally:
            await engine.dispose()

    def _chains(self) -> list[tuple[Path, str]]:
        own = [(self.scripts, _VERSION_TABLE)] if self.scripts is not None else []
        return own + [(e.scripts, e.version_table) for e in self.embedded]


def _current(connection: Connection, version_table: str) -> str | None:
    if not connection.dialect.has_table(connection, version_table):
        return None
    return connection.scalar(text(f'SELECT version_num FROM "{version_table}"'))


def _known(directory: ScriptDirectory, current: str | None) -> bool:
    if current is None:
        return True
    try:
        directory.get_revision(current)
    except CommandError:
        return False
    return True


def _require(directory: ScriptDirectory, current: str | None) -> None:
    head = directory.get_current_head()
    if current == head or not _known(directory, current):
        return
    raise SchemaBehind(
        f"库的表结构是 {current or '空的'}，这一版代码要 {head}：先跑 migrate 再启动"
    )


class _Lock:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine.execution_options(isolation_level="AUTOCOMMIT")
        self._postgres = engine.dialect.name == "postgresql"

    async def __aenter__(self) -> None:
        if not self._postgres:
            return
        self._conn = await self._engine.connect()
        if not await self._conn.scalar(text(f"SELECT pg_try_advisory_lock({_LOCK})")):
            logger.info("别的副本正在迁移，等它做完")
            await self._conn.execute(text(f"SELECT pg_advisory_lock({_LOCK})"))

    async def __aexit__(self, *exc: object) -> None:
        if self._postgres:
            await self._conn.close()
