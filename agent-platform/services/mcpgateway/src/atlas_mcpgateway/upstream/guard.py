"""上游地址的检查（多租户设计 §8「租户填的地址不能指向平台内部」）。实现在 atlas_netguard。

上游地址（MCP 地址、REST 基地址和 OpenAPI 地址、gRPC 地址、OAuth2 的 Token 地址）是租户自己填的，
网关替它去连。平台内部服务之间凭请求头上写的身份互相信任，租户能让网关去连内部地址，就等于借网关
冒充别人。所以：

    登记、改连接时    检查一次（地址不对直接 422，给管理员看原因）
    真正连接时        HTTP（REST、OAuth2、MCP）在建 TCP 连接那一刻解析、检查、直接连检查过的 IP；
                      gRPC 先解析检查、再按 IP 建连接 —— 没有「先查后连」两次解析之间的窗口

不允许的：所有非公网地址（回环、链路本地含 169.254.169.254、私有网段含集群的 Pod / Service 网段、
运营商级 NAT、组播、保留、未指定地址）。私有化部署里上游确实在内网的，部署时把网段加进
settings.upstream_allow_cidrs。

★ 只防「借网关进内网」，不做别的流量治理。
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from atlas_netguard import AddressBlocked, AddressError, AddressGuard, AddressPolicy

from . import UpstreamUnavailable

__all__ = ["UpstreamBlocked", "address_guard", "as_upstream_error", "upstream_errors"]


class UpstreamBlocked(UpstreamUnavailable):
    """上游地址指向内部网络：没有连，也不会连。"""


def address_guard(allow_cidrs: Iterable[str] = ()) -> AddressGuard:
    return AddressGuard(AddressPolicy.of(public_only=True, allowed=allow_cidrs))


def as_upstream_error(exc: AddressError) -> UpstreamUnavailable:
    if isinstance(exc, AddressBlocked):
        return UpstreamBlocked(f"上游地址 {exc}")
    return UpstreamUnavailable(f"上游地址 {exc}")


@contextmanager
def upstream_errors() -> Iterator[None]:
    """地址检查的错误 → 上游不可用（UpstreamBlocked 是它的一种）。"""
    try:
        yield
    except AddressError as exc:
        raise as_upstream_error(exc) from exc
