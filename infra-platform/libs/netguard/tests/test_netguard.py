"""出站地址守卫：策略、解析检查、连接时钉 IP。"""

from __future__ import annotations

import ipaddress
from typing import Any

import httpx
import pytest
from atlas_netguard import (
    LOCAL_NETWORKS,
    AddressBlocked,
    AddressGuard,
    AddressPolicy,
    AddressUnresolvable,
    PinnedBackend,
    host_port,
    pin,
)

ip = ipaddress.ip_address


def _resolver(table: dict[str, list[str]]) -> Any:
    calls: list[str] = []

    async def resolve(host: str, port: int | None) -> list[str]:
        calls.append(host)
        if host not in table:
            raise OSError("Name or service not known")
        return table[host]

    resolve.calls = calls  # type: ignore[attr-defined]
    return resolve


# ── 策略 ──────────────────────────────────────────────────────────────────


def test_public_only_blocks_every_non_public_address() -> None:
    policy = AddressPolicy.of(public_only=True)
    for bad in (
        "127.0.0.1",
        "10.0.0.8",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "fd00::1",
        "fe80::1",
        "::ffff:10.0.0.1",
    ):
        assert policy.blocks(ip(bad)), bad
    for good in ("8.8.8.8", "93.184.216.34", "2606:4700:4700::1111", "::ffff:8.8.8.8"):
        assert not policy.blocks(ip(good)), good


def test_allowed_networks_win_but_never_for_multicast_or_unspecified() -> None:
    policy = AddressPolicy.of(public_only=True, allowed=["10.1.0.0/16", "0.0.0.0/0"])
    assert not policy.blocks(ip("10.1.2.3"))
    assert policy.blocks(ip("0.0.0.0"))
    assert policy.blocks(ip("239.1.1.1"))


def test_denied_only_policy_lets_intranet_through() -> None:
    """报表的用法：只拒绝平台自己的网段，企业内网的库照常能连。"""
    policy = AddressPolicy.of(
        public_only=False,
        denied=[*LOCAL_NETWORKS, "10.244.0.0/16", "10.96.0.0/12"],
        allowed=["10.99.99.99/32"],
    )
    assert not policy.blocks(ip("192.168.10.5"))
    assert not policy.blocks(ip("10.8.0.1"))
    assert not policy.blocks(ip("10.99.99.99"))  # 例外
    for bad in ("10.244.3.4", "10.96.0.1", "127.0.0.1", "169.254.169.254", "::ffff:10.244.0.1"):
        assert policy.blocks(ip(bad)), bad


def test_bad_network_text_is_an_error() -> None:
    with pytest.raises(ValueError):
        AddressPolicy.of(public_only=False, denied=["10.0.0.0/33"])


# ── 解析与检查 ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("target", "expected"),
    [
        ("https://mcp.example.com/sse", ("mcp.example.com", None)),
        ("http://h.example:8080/x", ("h.example", 8080)),
        ("grpc.example:50051", ("grpc.example", 50051)),
        ("dns:///grpc.example:443", ("grpc.example", 443)),
        ("[fd00::1]:50051", ("fd00::1", 50051)),
        ("fd00::1", ("fd00::1", None)),
        ("10.0.0.1", ("10.0.0.1", None)),
    ],
)
def test_host_port(target: str, expected: tuple[str, int | None]) -> None:
    assert host_port(target) == expected


async def test_one_private_answer_blocks_the_whole_name() -> None:
    guard = AddressGuard(
        AddressPolicy.of(public_only=True),
        resolver=_resolver({"dual.example": ["93.184.216.34", "10.0.0.8"]}),
    )
    with pytest.raises(AddressBlocked, match="内部网络") as caught:
        await guard.resolve("dual.example", 443)
    assert caught.value.ips == ("10.0.0.8",)


async def test_pinned_prefers_ipv4_and_literals_skip_dns() -> None:
    resolver = _resolver({"v6first.example": ["2606:4700:4700::1111", "93.184.216.34"]})
    guard = AddressGuard(AddressPolicy.of(public_only=True), resolver=resolver)
    assert str(await guard.pinned("v6first.example")) == "93.184.216.34"
    assert str(await guard.pinned("8.8.8.8")) == "8.8.8.8"
    assert resolver.calls == ["v6first.example"]


async def test_unresolvable_is_not_safe() -> None:
    guard = AddressGuard(AddressPolicy.of(public_only=True), resolver=_resolver({}))
    with pytest.raises(AddressUnresolvable):
        await guard.check("https://nowhere.example/x")
    with pytest.raises(AddressUnresolvable):
        await guard.check("http://h.example:99999/")


async def test_check_accepts_urls_and_grpc_targets() -> None:
    guard = AddressGuard(
        AddressPolicy.of(public_only=True, allowed=["10.1.0.0/16"]),
        resolver=_resolver({"ok.example": ["8.8.8.8"]}),
    )
    await guard.check("https://ok.example/mcp")
    await guard.check("10.1.2.3:443")
    for bad in ("http://127.0.0.1:9", "dns:///127.0.0.1:1", "http://100.64.0.1", "[::1]:50051"):
        with pytest.raises(AddressBlocked):
            await guard.check(bad)


def test_static_reason_without_dns() -> None:
    guard = AddressGuard(AddressPolicy.of(public_only=True))
    assert guard.static_reason("https://api.anthropic.com/v1/messages") is None
    for bad in (
        "http://localhost:8030",
        "http://atlas-usercenter:8030",
        "http://atlas-usercenter.atlas-system.svc.cluster.local:8030",
        "http://169.254.169.254/latest/meta-data",
        "http://100.64.0.1/internal",
    ):
        assert guard.static_reason(bad), bad
    # 部署时放开了内网网段：内部主机名交给连接时按 IP 判断
    opened = AddressGuard(AddressPolicy.of(public_only=True, allowed=["10.0.0.0/8"]))
    assert opened.static_reason("http://llm.corp.internal:8000") is None


# ── 连接时钉 IP ───────────────────────────────────────────────────────────


class _Inner:
    def __init__(self) -> None:
        self.connected: list[tuple[str, int]] = []

    async def connect_tcp(self, host: str, port: int, **_: Any) -> str:
        self.connected.append((host, port))
        if host == "93.184.216.1":
            raise OSError("connection refused")
        return "stream"


async def test_pinned_backend_connects_to_the_checked_ip_once() -> None:
    answers = [["93.184.216.34"], ["127.0.0.1"]]  # 第二次解析若发生，就是重绑定到本机

    async def rebinding(host: str, port: int | None) -> list[str]:
        return answers.pop(0)

    inner = _Inner()
    backend = PinnedBackend(
        inner, AddressGuard(AddressPolicy.of(public_only=True), resolver=rebinding)
    )
    assert await backend.connect_tcp("rebind.example", 443) == "stream"
    assert inner.connected == [("93.184.216.34", 443)]
    assert len(answers) == 1


async def test_pinned_backend_tries_next_ip_and_refuses_unix_sockets() -> None:
    inner = _Inner()
    guard = AddressGuard(
        AddressPolicy.of(public_only=True),
        resolver=_resolver({"two.example": ["93.184.216.1", "93.184.216.2"]}),
    )
    backend = PinnedBackend(inner, guard)
    assert await backend.connect_tcp("two.example", 443) == "stream"
    assert inner.connected == [("93.184.216.1", 443), ("93.184.216.2", 443)]
    with pytest.raises(AddressBlocked):
        await backend.connect_unix_socket("/var/run/docker.sock")


async def test_pin_blocks_before_any_request_leaves() -> None:
    guard = AddressGuard(
        AddressPolicy.of(public_only=True), resolver=_resolver({"inner.example": ["10.0.0.8"]})
    )
    async with httpx.AsyncClient(transport=pin(httpx.AsyncHTTPTransport(), guard)) as client:
        with pytest.raises(AddressBlocked):
            await client.get("http://inner.example/")


def test_pin_fits_httpx2_too() -> None:
    httpx2 = pytest.importorskip("httpx2")
    transport = pin(httpx2.AsyncHTTPTransport(), AddressGuard(AddressPolicy.of(public_only=True)))
    assert isinstance(transport._pool._network_backend, PinnedBackend)
