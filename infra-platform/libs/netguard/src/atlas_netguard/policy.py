from __future__ import annotations

import ipaddress
from collections.abc import Iterable
from dataclasses import dataclass

__all__ = ["LOCAL_NETWORKS", "AddressPolicy", "IPAddress", "Network"]

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
Network = ipaddress.IPv4Network | ipaddress.IPv6Network

LOCAL_NETWORKS: tuple[str, ...] = (
    "127.0.0.0/8",
    "::1/128",
    "0.0.0.0/8",
    "169.254.0.0/16",
    "fe80::/10",
)


def _networks(raw: Iterable[str]) -> tuple[Network, ...]:
    return tuple(ipaddress.ip_network(str(n).strip(), strict=False) for n in raw if str(n).strip())


@dataclass(frozen=True)
class AddressPolicy:
    public_only: bool = True
    denied: tuple[Network, ...] = ()
    allowed: tuple[Network, ...] = ()

    @classmethod
    def of(
        cls, *, public_only: bool, denied: Iterable[str] = (), allowed: Iterable[str] = ()
    ) -> AddressPolicy:
        return cls(public_only=public_only, denied=_networks(denied), allowed=_networks(allowed))

    def blocks(self, ip: IPAddress) -> bool:
        mapped = ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) else None
        if mapped is not None:
            return self.blocks(mapped)
        if ip.is_multicast or ip.is_unspecified:
            return True
        if any(ip in net for net in self.allowed):
            return False
        if any(ip in net for net in self.denied):
            return True
        return self.public_only and not ip.is_global
