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
            except Exception as exc:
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
