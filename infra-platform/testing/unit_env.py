from __future__ import annotations

import json
import os
import socket
from collections.abc import Iterator
from typing import Any

import fakeredis
import mock_pg
import pytest

__all__ = ["DATABASE_URL", "REDIS_URL", "redis_keys", "redis_server"]

DATABASE_URL = mock_pg.URL
REDIS_URL = "redis://unit-test.invalid:6379/0"

for _name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_name, None)
    os.environ.pop(_name.lower(), None)

os.environ["DATABASE_URL"] = DATABASE_URL
os.environ["REDIS_URL"] = REDIS_URL

_servers: dict[str, fakeredis.FakeServer] = {}


def redis_server(url_or_host: str = "unit-test.invalid", port: int = 6379) -> fakeredis.FakeServer:
    return _servers.setdefault(f"{url_or_host}:{port}", fakeredis.FakeServer())


def redis_keys() -> set[str]:
    return {k.decode() for server in _servers.values() for db in server.dbs.values() for k in db}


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
    pass


def _only_own_ports() -> None:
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


def _lost(given: Any, sent: Any, at: str = "") -> Iterator[str]:
    if isinstance(given, dict) and isinstance(sent, dict):
        for key, value in given.items():
            where = f"{at}.{key}" if at else str(key)
            if isinstance(key, str) and key not in sent:
                yield where
            elif isinstance(key, str):
                yield from _lost(value, sent[key], where)
    elif isinstance(given, list | tuple) and isinstance(sent, list):
        for a, b in zip(given, sent, strict=False):
            yield from _lost(a, b, at)


def _no_field_is_dropped() -> None:
    try:
        from fastapi import routing
    except ImportError:
        return
    real = routing.serialize_response

    async def serialize(*, response_content: Any, **options: Any) -> Any:
        out = await real(response_content=response_content, **options)
        excluded = any(v for k, v in options.items() if k in ("include", "exclude"))
        if options.get("field") is not None and not excluded:
            sent = json.loads(out) if isinstance(out, bytes) else out
            if lost := sorted(set(_lost(response_content, sent))):
                raise AssertionError(f"返回类型里没有声明这些字段，发不出去：{'、'.join(lost)}")
        return out

    routing.serialize_response = serialize


mock_pg.install()
_no_field_is_dropped()
_fake_redis_connections()
_only_own_ports()


@pytest.fixture(autouse=True)
def _fresh_backends() -> Iterator[None]:
    mock_pg.reset()
    _servers.clear()
    yield


@pytest.fixture(autouse=True)
def _errors_are_registered() -> Iterator[None]:
    try:
        from atlas_servicekit import ErrorCatalog
    except ImportError:
        yield
        return
    unknown: list[str] = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ErrorCatalog, "report", unknown.append)
        yield
    assert not unknown, "\n".join(unknown)
