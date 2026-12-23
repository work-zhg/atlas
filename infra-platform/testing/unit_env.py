"""单元测试的环境（pytest 插件，根 pyproject 的 addopts 里启用）：不依赖任何外部服务。

    PostgreSQL   postgresql+asyncpg://… 的引擎都用内存里的假驱动（mock_pg）
    Redis        连接都落到进程内的 fakeredis，地址不同的各存各的
    其他地址     只许连本进程自己起的端口；连别的一律「连不上」

每个用例开始前，数据库回到种子数据、Redis 清空。
"""

from __future__ import annotations

import os
import socket
from collections.abc import Iterator
from typing import Any

import fakeredis
import mock_pg
import pytest

__all__ = ["DATABASE_URL", "REDIS_URL"]

DATABASE_URL = mock_pg.URL
REDIS_URL = "redis://unit-test.invalid:6379/0"

# 配置从环境变量取地址的服务：不读开发机 .env 里的
os.environ["DATABASE_URL"] = DATABASE_URL
os.environ["REDIS_URL"] = REDIS_URL

_servers: dict[str, fakeredis.FakeServer] = {}


def redis_server(url_or_host: str = "unit-test.invalid", port: int = 6379) -> fakeredis.FakeServer:
    """这个地址上的假 Redis。用例可以把它的 connected 设成 False 模拟断线。"""
    return _servers.setdefault(f"{url_or_host}:{port}", fakeredis.FakeServer())


def _fake_redis_connections() -> None:
    from redis import connection as sync_connection
    from redis.asyncio import connection as async_connection

    for module, fake in (
        (async_connection, fakeredis.aioredis.FakeConnection),
        (sync_connection, fakeredis.FakeConnection),
    ):
        real = module.ConnectionPool.__init__

        def init(self: Any, *args: Any, _real: Any = real, _fake: Any = fake, **kw: Any) -> None:
            kw["connection_class"] = _fake
            kw["server"] = redis_server(kw.get("host", "localhost"), kw.get("port", 6379))
            _real(self, *(), **kw)

        module.ConnectionPool.__init__ = init


class NotAllowed(ConnectionRefusedError):
    """算「连不上」：被测的代码照连不上处理，不会悄悄依赖上开发机的服务。"""


def _only_own_ports() -> None:
    """只许连本进程正在监听的端口。"""
    mine: set[int] = set()
    bind, connect, connect_ex = socket.socket.bind, socket.socket.connect, socket.socket.connect_ex

    def note(self: socket.socket, address: Any) -> None:
        bind(self, address)
        if self.family in (socket.AF_INET, socket.AF_INET6):
            mine.add(self.getsockname()[1])

    def check(self: socket.socket, address: Any) -> None:
        if self.family in (socket.AF_INET, socket.AF_INET6) and address[1] not in mine:
            raise NotAllowed(f"单元测试不许连外部服务：{address[0]}:{address[1]}")

    def guarded(self: socket.socket, address: Any) -> Any:
        check(self, address)
        return connect(self, address)

    def guarded_ex(self: socket.socket, address: Any) -> Any:
        check(self, address)
        return connect_ex(self, address)

    socket.socket.bind = note  # type: ignore[method-assign]
    socket.socket.connect = guarded  # type: ignore[method-assign]
    socket.socket.connect_ex = guarded_ex  # type: ignore[method-assign]


mock_pg.install()
_fake_redis_connections()
_only_own_ports()


@pytest.fixture(autouse=True)
def _fresh_backends() -> Iterator[None]:
    mock_pg.reset()
    _servers.clear()
    yield
