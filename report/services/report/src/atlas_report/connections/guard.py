"""AddressGuard：分析库的地址不能是平台自己的网络（c4-model/report/code-connections.html）。

把主机名解析成 IP，任何一个落在拒绝的网段里（系统参数 conn.denied_networks：集群 Pod / Service、
节点、本机、169.254 和云平台内部地址）就拒绝；通过的 IP 交给连接直接用，防止检查完又解析到别处
（DNS 重绑定）。测试连接和每次建新连接都查。

★ 拒绝的是平台自己的网段，不是所有内网：企业的库常在专线或内网后面。服务的网络策略只放行集群外地址，
  是第二道。
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Sequence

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
    def __init__(self, resolver: Resolver | None = None) -> None:
        self._resolve = resolver or _system_resolver

    async def pinned(self, host: str, denied: Sequence[str]) -> str:
        """检查过的 IP（IPv4 优先）。任何一个解析结果落在拒绝的网段里都不行。"""
        networks = [ipaddress.ip_network(n, strict=False) for n in denied]
        host = host.strip().strip("[]")
        try:
            ips = [ipaddress.ip_address(host)]
        except ValueError:
            try:
                raw = await self._resolve(host)
            except OSError as exc:
                raise UnresolvableAddress(host) from exc
            ips = []
            for r in raw:
                try:
                    ips.append(ipaddress.ip_address(r.split("%")[0]))
                except ValueError:
                    continue
        if not ips:
            raise UnresolvableAddress(host)
        for ip in ips:
            mapped = ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) else None
            for candidate in (ip, mapped):
                if candidate is None:
                    continue
                if candidate.is_unspecified or candidate.is_multicast:
                    raise UnsafeAddress(host, str(ip))
                if any(candidate.version == n.version and candidate in n for n in networks):
                    raise UnsafeAddress(host, str(ip))
        ipv4 = [ip for ip in ips if ip.version == 4]
        return str((ipv4 or ips)[0])
