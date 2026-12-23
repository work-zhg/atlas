"""AddressGuard：分析库的地址不能是平台自己的网络（c4-model/report/code-connections.html）。

规则和解析在 atlas_netguard（只拒名单）。拒绝的网段 = 部署注入的平台网段
（settings.platform_networks：集群 Pod / Service 网段、节点地址，一律拒绝）+ 系统参数
conn.denied_networks（默认本机、链路本地）；系统参数 conn.allowed_networks 里的是例外。

把主机名解析成 IP，任何一个落在拒绝的网段里就拒绝；通过的 IP 交给连接直接用，防止检查完又解析到
别处（DNS 重绑定）。测试连接和每次建新连接都查。

★ 只查企业填的地址。平台登记的连接（Connection.provided）不是企业填的，只解析（resolved）。
★ 拒绝的是平台自己的网段，不是所有内网：企业的库常在专线或内网后面。服务的网络策略只放行集群外地址，
  是第二道。
"""

from __future__ import annotations

import asyncio
import socket
from collections.abc import Awaitable, Callable, Sequence

from atlas_netguard import AddressBlocked, AddressPolicy, AddressUnresolvable
from atlas_netguard import AddressGuard as _NetGuard

__all__ = ["AddressGuard", "UnresolvableAddress", "UnsafeAddress"]

Resolver = Callable[[str], Awaitable[list[str]]]


class UnsafeAddress(Exception):
    def __init__(self, host: str, ip: str) -> None:
        super().__init__(f"{host} 解析到 {ip}：这是平台自己的网络，不能作为分析库")
        self.host = host
        self.ip = ip


class UnresolvableAddress(Exception):
    def __init__(self, host: str) -> None:
        super().__init__(f"地址 {host} 解析不了")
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
        """检查过的 IP（IPv4 优先）。任何一个解析结果落在拒绝的网段里都不行。"""
        return await self._pin(host, denied=[*self._platform, *denied], allowed=allowed)

    async def resolved(self, host: str) -> str:
        """平台登记的地址：不查网段，只解析成 IP。"""
        return await self._pin(host, denied=(), allowed=())

    async def _pin(self, host: str, *, denied: Sequence[str], allowed: Sequence[str]) -> str:
        policy = AddressPolicy.of(public_only=False, denied=denied, allowed=allowed)
        try:
            return str(await _NetGuard(policy, resolver=self._resolve).pinned(host))
        except AddressBlocked as exc:
            raise UnsafeAddress(exc.host, ", ".join(exc.ips) or exc.host) from exc
        except AddressUnresolvable as exc:
            raise UnresolvableAddress(exc.host) from exc
