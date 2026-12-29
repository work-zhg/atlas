from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from .i18n import t
from .policy import AddressPolicy, IPAddress

__all__ = [
    "AddressBlocked",
    "AddressError",
    "AddressGuard",
    "AddressUnresolvable",
    "Resolver",
    "host_port",
]

Resolver = Callable[[str, int | None], Awaitable[list[str]]]

_INTERNAL_SUFFIXES = (".localhost", ".local", ".internal", ".svc", ".cluster.local")


class AddressError(Exception):
    def __init__(self, host: str, message: str) -> None:
        super().__init__(message)
        self.host = host


class AddressBlocked(AddressError):
    def __init__(self, host: str, ips: tuple[str, ...] = ()) -> None:
        seen = ", ".join(ips) if ips != (host,) else ""
        super().__init__(
            host,
            t("address.blockedAt", host=host, ips=seen)
            if seen
            else t("address.blocked", host=host),
        )
        self.ips = ips


class AddressUnresolvable(AddressError):
    def __init__(self, host: str, reason: str = "") -> None:
        super().__init__(
            host,
            t("address.unresolvableBecause", host=host, reason=reason)
            if reason
            else t("address.unresolvable", host=host),
        )


async def _system_resolver(host: str, port: int | None) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def host_port(target: str) -> tuple[str, int | None]:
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
            raise AddressUnresolvable(host, t("address.noHost"))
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
            raise AddressUnresolvable(target, t("address.malformed")) from exc
        await self.resolve(host, port)

    def static_reason(self, target: str) -> str | None:
        try:
            host, _ = host_port(target)
        except ValueError:
            return t("address.malformed")
        if not host:
            return t("address.noHost")
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            internal = self.policy.public_only and not self.policy.allowed
            inside = internal and _is_internal_hostname(host)
            return t("address.internal", host=host) if inside else None
        return t("address.internal", host=ip) if self.policy.blocks(ip) else None
