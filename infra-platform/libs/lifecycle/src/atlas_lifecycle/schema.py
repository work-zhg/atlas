"""建表与检查：几个副本同时起来也不会互相撞（横向扩展设计 §3.2、§3.3）。

    ServiceSchema    一个服务的库：自己的迁移脚本 + 嵌在同一个库里的公共库的表
    EmbeddedSchema   公共库自带的表（应用配置、运营接口）：迁移脚本 + 自己的版本表

★ 迁移拿着一把库级的锁做完：几个副本的初始化容器同时跑 migrate，只有一个在迁移，别的等它做完，
  再看一遍（这时已经是最新，什么都不做）。alembic 自己不加锁，同时跑会重复建表、报错退出。
★ 起服务之前只检查、不迁移：库比代码旧就不启动，旧副本继续服务，而不是新副本带着错误接流量。
★ 库比代码新：迁移什么都不做，服务照常启动。滚动发布期间旧副本重启、退回上一版，都是这样
  （表结构「先加后删」，旧代码能跑）。
"""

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

#: 迁移锁：PostgreSQL 的 advisory lock 按库分开，各服务的库互不影响，一个名字就够
_LOCK = "hashtextextended('atlas:migrate', 0)"
#: 服务自己的迁移用的版本表（alembic 的默认名字）
_VERSION_TABLE = "alembic_version"


class SchemaBehind(RuntimeError):
    """库的版本低于这一版代码要的：先跑迁移。"""


@dataclass(frozen=True)
class EmbeddedSchema:
    """公共库自带的表，建在宿主自己的库里。

    env.py 从 config.attributes 拿宿主给的连接（connection）和版本表的名字（version_table）；
    版本表和宿主的分开，互不影响。
    """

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
    #: 服务自己的迁移脚本；没有自己的表（设备网关）为空
    scripts: Path | None
    embedded: tuple[EmbeddedSchema, ...] = ()

    # ------------------------------------------------------------------ 迁移

    def migrate(
        self,
        database_url: str,
        revision: str = "head",
        *,
        after: Callable[[AsyncEngine], Awaitable[None]] | None = None,
    ) -> None:
        """升级到最新。after：建完表接着做的（同步内置数据），也在锁里；给它的是迁移用的连接 ——
        迁移的容器里可能只有迁移账号。"""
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
                        # ★ 服务的 env.py 自己起事件循环连库，所以放到另一个线程里跑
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

    # ------------------------------------------------------------------ 检查

    def require_current(self, database_url: str) -> None:
        """起服务之前调。库比代码旧抛 SchemaBehind。"""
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
    """这一版代码认不认识库现在的版本；不认识就是库比代码新。"""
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
    """整个迁移期间占着的库级锁：单独一条连接，进程崩了连接一断就自动放开。

    ★ 要直接连 PostgreSQL：经事务级连接池（PgBouncer）时会话级的锁不可靠。
    """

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
            await self._conn.close()  # NullPool：关连接就放开了锁
