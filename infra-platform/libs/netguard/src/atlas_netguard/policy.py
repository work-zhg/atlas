"""AddressPolicy：哪些地址不能连。

两种用法：

    只连公网   public_only=True：私有、回环、链路本地、运营商级 NAT、保留这些非公网地址都不行。
               租户填的地址本该在公网上（MCP 上游、模型供应商、用户自己填的 SSH 主机）
    只拒名单   public_only=False：只拒绝 denied 里的网段。报表的分析库常在企业内网、专线后面，
               只能拒绝平台自己的网段（部署注入）

判断顺序：组播、未指定地址一律不行 → 在 allowed 里的行（私有化部署里上游确实在内网）→ 在 denied 里的
不行 → public_only 时不是公网地址的不行。IPv4 映射的 IPv6（::ffff:10.0.0.1）按它映射的 IPv4 判断。
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable
from dataclasses import dataclass

__all__ = ["LOCAL_NETWORKS", "AddressPolicy", "IPAddress", "Network"]

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
Network = ipaddress.IPv4Network | ipaddress.IPv6Network

#: 本机、「本网络」、链路本地（云上的元数据服务 169.254.169.254）：哪种用法都不该连到这里
LOCAL_NETWORKS: tuple[str, ...] = (
    "127.0.0.0/8",
    "::1/128",
    "0.0.0.0/8",
    "169.254.0.0/16",
    "fe80::/10",
)


def _networks(raw: Iterable[str]) -> tuple[Network, ...]:
    """网段文本 → 网段。写错的抛 ValueError（部署配置、系统参数写错要让人看见，不能悄悄放行）。"""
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
