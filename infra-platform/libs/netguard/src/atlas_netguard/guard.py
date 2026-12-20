"""AddressGuard：解析域名、逐个检查全部 IP，给出检查过的 IP。

    resolve(host, port)   → 全部 IP（每个都检查过）；有一个不行就整个拒绝（一半公网一半内网的
                            域名，连哪个由系统决定，只能都不连）
    pinned(host, port)    → 其中一个（IPv4 优先），调用方直接连它，不再自己解析
    check(target)         URL、「主机:端口」、gRPC 的 dns:///主机:端口 都认：登记时先查一遍，地址
                          不对当场告诉管理员
    static_reason(target) 不解析域名的检查：IP 字面量照查；只连公网时，集群内网的主机名
                          （localhost、没有点的短名、.svc、.cluster.local、.internal、.local）直接拒绝。
                          经出网代理连接（外网域名本机解析不了）和登记时用

★ 只有「检查完直接连检查过的 IP」才防得住 DNS 重绑定：HTTP 用 pinning.py，别的协议用 pinned()。
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from .policy import AddressPolicy, IPAddress

__all__ = [
    "AddressBlocked",
    "AddressError",
    "AddressGuard",
    "AddressUnresolvable",
    "Resolver",
    "host_port",
]

#: (主机, 端口) → 解析出的 IP 文本。测试里换成假的
Resolver = Callable[[str, int | None], Awaitable[list[str]]]

_INTERNAL_SUFFIXES = (".localhost", ".local", ".internal", ".svc", ".cluster.local")


class AddressError(Exception):
    def __init__(self, host: str, message: str) -> None:
        super().__init__(message)
        self.host = host


class AddressBlocked(AddressError):
    """地址指向不许连的网络：没有连，也不会连。ips：不许连的那几个。"""

    def __init__(self, host: str, ips: tuple[str, ...] = ()) -> None:
        detail = f"（{', '.join(ips)}）" if ips and ips != (host,) else ""
        super().__init__(host, f"{host} 指向内部网络{detail}，不能连接")
        self.ips = ips


class AddressUnresolvable(AddressError):
    """解析不了（域名不存在、DNS 不通、地址写得不对）：按连不上处理，不当成「安全」。"""

    def __init__(self, host: str, reason: str = "") -> None:
        super().__init__(host, f"解析不了 {host}" + (f"：{reason}" if reason else ""))


async def _system_resolver(host: str, port: int | None) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def host_port(target: str) -> tuple[str, int | None]:
    """URL（http://h:p/…）、「主机:端口」、[v6]:端口、gRPC 的 dns:///h:p、裸 IP → (主机, 端口)。

    写得不对抛 ValueError。
    """
    raw = target.strip()
    try:
        return str(ipaddress.ip_address(raw.strip("[]"))), None
    except ValueError:
        pass
    if "://" not in raw or raw.startswith("dns:"):
        raw = "//" + raw.removeprefix("dns:").lstrip("/")
    parts = urlsplit(raw)
    return parts.hostname or "", parts.port


def _is_internal_hostname(host: str) -> bool:
    name = host.strip().lower().rstrip(".")
    return not name or name == "localhost" or "." not in name or name.endswith(_INTERNAL_SUFFIXES)


class AddressGuard:
    def __init__(self, policy: AddressPolicy, *, resolver: Resolver | None = None) -> None:
        self.policy = policy
        self._resolve = resolver or _system_resolver

    async def resolve(self, host: str, port: int | None = None) -> list[IPAddress]:
        clean = host.strip().strip("[]").rstrip(".")
        if not clean:
            raise AddressUnresolvable(host, "地址里没有主机名")
        try:
            ips: list[IPAddress] = [ipaddress.ip_address(clean.split("%", 1)[0])]
        except ValueError:
            try:
                raw = await self._resolve(clean, port)
            except OSError as exc:
                raise AddressUnresolvable(clean, str(exc)) from exc
            found: dict[IPAddress, None] = {}
            for text in raw:
                try:
                    found[ipaddress.ip_address(text.split("%", 1)[0])] = None
                except ValueError:
                    continue
            ips = list(found)
        if not ips:
            raise AddressUnresolvable(clean)
        bad = tuple(str(ip) for ip in ips if self.policy.blocks(ip))
        if bad:
            raise AddressBlocked(clean, bad)
        return ips

    async def pinned(self, host: str, port: int | None = None) -> IPAddress:
        ips = await self.resolve(host, port)
        return next((ip for ip in ips if ip.version == 4), ips[0])

    async def check(self, target: str) -> None:
        try:
            host, port = host_port(target)
        except ValueError as exc:
            raise AddressUnresolvable(target, "地址写得不对") from exc
        await self.resolve(host, port)

    def static_reason(self, target: str) -> str | None:
        try:
            host, _ = host_port(target)
        except ValueError:
            return "地址写得不对"
        if not host:
            return "地址里没有主机名"
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            internal = self.policy.public_only and not self.policy.allowed
            return (
                f"地址指向内部网络（{host}）" if internal and _is_internal_hostname(host) else None
            )
        return f"地址指向内部网络（{ip}）" if self.policy.blocks(ip) else None
