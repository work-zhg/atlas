from __future__ import annotations

import ipaddress
import re
from collections.abc import Iterator
from dataclasses import dataclass, replace

from ..catalog.connection import grpc_address, http_url
from ..catalog.definitions import SERVICE_NAME_PATTERN
from ..catalog.failures import host_of
from ..i18n import t
from ..upstream import ConnectProblem, DiscoveryFailed, UpstreamUnavailable
from ..upstream.credentials import UpstreamCredential
from ..upstream.gateway import UpstreamGateway
from ..upstream.kinds import ServiceKind
from ..upstream.mcp import TRANSPORTS
from ..upstream.spec import Discovered, UpstreamSpec

__all__ = ["Detected", "Detector", "Where", "candidate_names"]

_NO_CREDENTIAL = UpstreamCredential.of(None, None)
_COMMON_LABELS = ("www", "api", "mcp", "openapi", "gateway", "grpc")
_NAME = re.compile(SERVICE_NAME_PATTERN)
_NAME_MAX = 24
_TLS_PORT = "443"


@dataclass(frozen=True)
class Where:
    kind: ServiceKind
    address: str = ""
    base_url: str = ""
    file: bytes | None = None


@dataclass(frozen=True)
class Detected:
    spec: UpstreamSpec
    found: Discovered

    @property
    def skipped(self) -> list[str]:
        return [
            *(o.key for o in self.found.operations if o.unsupported),
            *(m.key for m in self.found.methods if m.unsupported),
        ]


class Detector:
    def __init__(self, upstream: UpstreamGateway, *, timeout_s: float) -> None:
        self._upstream = upstream
        self._timeout_s = timeout_s

    async def find(self, where: Where, credential: UpstreamCredential | None) -> Detected:
        match where.kind:
            case ServiceKind.MCP:
                return await self._mcp(where, credential or _NO_CREDENTIAL)
            case ServiceKind.REST:
                return await self._rest(where, credential)
            case ServiceKind.GRPC:
                return await self._grpc(where, credential or _NO_CREDENTIAL)

    async def _mcp(self, where: Where, credential: UpstreamCredential) -> Detected:
        url = http_url(where.address, t("service.mcpUrl"))
        tried = [
            UpstreamSpec(where.kind, {"url": url, "transport": transport}, credential)
            for transport in TRANSPORTS
        ]
        return await self._first(tried, when=ConnectProblem.NOT_MCP)

    async def _rest(self, where: Where, credential: UpstreamCredential | None) -> Detected:
        url = http_url(where.address, t("service.openApiUrl"), required=False)
        base = http_url(where.base_url, t("service.baseUrl"), required=not url and not where.file)
        spec = UpstreamSpec(
            where.kind,
            {"base_url": base, "spec_url": url},
            credential or _NO_CREDENTIAL,
            where.file,
        )
        found = await self._discover(spec)
        base = base or found.base_url
        if not base:
            raise DiscoveryFailed(t("connect.baseUrlMissing"), ConnectProblem.BASE_URL_MISSING)
        if found.wants is not None and credential is None:
            raise DiscoveryFailed(
                t("connect.loginRequired"), ConnectProblem.LOGIN_REQUIRED, found.wants
            )
        spec = replace(spec, connection={"base_url": base, "spec_url": url})
        await self._allowed(spec)
        return Detected(spec, found)

    async def _grpc(self, where: Where, credential: UpstreamCredential) -> Detected:
        address = grpc_address(where.address)
        modes = ["tls", "plaintext"] if address.endswith(f":{_TLS_PORT}") else ["plaintext", "tls"]
        if credential.type == "mtls":
            modes = ["mtls"]
        connection = {
            "address": address,
            "discovery": "descriptor" if where.file else "reflection",
        }
        tried = [
            UpstreamSpec(where.kind, {**connection, "tls": tls}, credential, where.file)
            for tls in modes
        ]
        await self._allowed(tried[0])
        return await self._first(tried, when=ConnectProblem.UNREACHABLE)

    async def _first(self, tried: list[UpstreamSpec], *, when: ConnectProblem) -> Detected:
        failure: DiscoveryFailed | None = None
        # 逐个：前一种方式不认，才换后一种再问
        for spec in tried:
            try:
                return Detected(spec, await self._discover(spec))
            except DiscoveryFailed as exc:
                failure = exc
                if exc.problem is not when:
                    break
        assert failure is not None
        raise failure

    async def _discover(self, spec: UpstreamSpec) -> Discovered:
        return await self._upstream.discover(spec, timeout_s=self._timeout_s)

    async def _allowed(self, spec: UpstreamSpec) -> None:
        try:
            await self._upstream.check_addresses(spec)
        except UpstreamUnavailable as exc:
            raise DiscoveryFailed.of(exc) from exc


def candidate_names(detected: Detected) -> Iterator[str]:
    base = _base_name(detected)
    yield base
    for n in range(2, 100):
        suffix = f"-{n}"
        yield base[: _NAME_MAX - len(suffix)] + suffix


def _base_name(detected: Detected) -> str:
    for text in (_site(host_of(detected.spec.targets()[0])), detected.found.title):
        name = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:_NAME_MAX].strip("-")
        if _NAME.match(name):
            return name
    return "service"


def _site(host: str) -> str:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return next((x for x in host.split(".") if x not in _COMMON_LABELS), "")
    return ""
