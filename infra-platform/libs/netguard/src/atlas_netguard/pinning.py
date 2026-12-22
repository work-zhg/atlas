"""HTTP 连接时钉住检查过的 IP（防 DNS 重绑定）。

    transport = pin(httpx.AsyncHTTPTransport(...), guard)     # httpx
    transport = pin(httpx2.AsyncHTTPTransport(...), guard)    # MCP SDK 用的 httpx2

连接池每建一条 TCP 连接，都先经 guard.resolve 解析、检查全部 IP，再直接连 IP 字面量；TLS 的 SNI 和
证书校验仍按原来的主机名（httpcore 建好 TCP 之后按请求地址里的主机名做 TLS），Host 头不变。
复用的空闲连接当初建的时候查过，不再查。

★ 按鸭子类型写，不 import httpcore：httpcore 和 httpcore2 的网络后端接口一样（connect_tcp /
  connect_unix_socket / sleep），同一个类两边都能装。
★ httpx 没有公开的入口换网络后端，pin() 改的是 transport._pool._network_backend（私有属性）；
  升级 httpx / httpx2 后 tests/test_pinning.py 会发现。经代理（proxy=…）的 transport 不能用：
  那时连的是代理本身。
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol

from .guard import AddressBlocked
from .policy import IPAddress

__all__ = ["PinnedBackend", "pin"]


class _Resolves(Protocol):
    async def resolve(self, host: str, port: int | None = None) -> list[IPAddress]: ...


class PinnedBackend:
    def __init__(self, inner: Any, guard: _Resolves) -> None:
        self._inner = inner
        self._guard = guard

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> Any:
        ips = await self._guard.resolve(host, port)
        last: Exception | None = None
        # 逐个：连上一个就用它，连不上才试下一个
        for ip in ips:
            try:
                return await self._inner.connect_tcp(
                    str(ip),
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except Exception as exc:  # 这个 IP 连不上就试下一个，同系统解析后的行为
                last = exc
        assert last is not None
        raise last

    async def connect_unix_socket(
        self, path: str, timeout: float | None = None, socket_options: Iterable[Any] | None = None
    ) -> Any:
        raise AddressBlocked(path)

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


def pin[T](transport: T, guard: _Resolves) -> T:
    pool = transport._pool  # type: ignore[attr-defined]
    pool._network_backend = PinnedBackend(pool._network_backend, guard)
    return transport
