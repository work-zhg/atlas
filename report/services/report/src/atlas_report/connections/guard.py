from __future__ import annotations

import asyncio
import socket
from collections.abc import Awaitable, Callable, Sequence

from atlas_netguard import AddressBlocked, AddressPolicy, AddressUnresolvable
from atlas_netguard import AddressGuard as _NetGuard

from ..i18n import t

__all__ = ["AddressGuard", "UnresolvableAddress", "UnsafeAddress"]

Resolver = Callable[[str], Awaitable[list[str]]]


class UnsafeAddress(Exception):
    def __init__(self, host: str, ip: str) -> None:
        super().__init__(t("source.internalAddress", host=host, ip=ip))
        self.host = host
        self.ip = ip


class UnresolvableAddress(Exception):
    def __init__(self, host: str) -> None:
        super().__init__(t("source.unresolved", host=host))
        self.host = host


async def _system_resolver(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


class AddressGuard:
    def __init__(
        self, resolver: Resolver | None = None, *, platform_networks: Sequence[str] = ()
    ) -> None:
        resolve = resolver or _system_resolver

        async def by_host(host: str, port: int | None) -> list[str]:
            return await resolve(host)

        self._resolve = by_host
        self._platform = tuple(platform_networks)

    async def pinned(self, host: str, denied: Sequence[str], allowed: Sequence[str] = ()) -> str:
        return await self._pin(host, denied=[*self._platform, *denied], allowed=allowed)

    async def resolved(self, host: str) -> str:
        return await self._pin(host, denied=(), allowed=())

    async def _pin(self, host: str, *, denied: Sequence[str], allowed: Sequence[str]) -> str:
        policy = AddressPolicy.of(public_only=False, denied=denied, allowed=allowed)
        try:
            return str(await _NetGuard(policy, resolver=self._resolve).pinned(host))
        except AddressBlocked as exc:
            raise UnsafeAddress(exc.host, ", ".join(exc.ips) or exc.host) from exc
        except AddressUnresolvable as exc:
            raise UnresolvableAddress(exc.host) from exc
