from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from ..errors import Invalid
from ..i18n import t
from ..upstream import grpc as grpc_up
from ..upstream.kinds import ServiceKind
from ..upstream.mcp import TRANSPORTS

__all__ = ["grpc_address", "http_url", "validate_connection"]

_ADDRESS = re.compile(r"^[\w.-]+:\d{1,5}$")
_DISCOVERY = ("reflection", "descriptor")


def http_url(value: Any, label: str, *, required: bool = True) -> str:
    url = str(value or "").strip()
    if not url and not required:
        return ""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Invalid(t("service.badUrl", label=label))
    return url


def grpc_address(value: Any) -> str:
    address = str(value or "").strip()
    address = address.partition("://")[2].rstrip("/") if "://" in address else address
    if not _ADDRESS.match(address):
        raise Invalid(t("service.grpcAddress"))
    return address


def validate_connection(kind: str, raw: Mapping[str, Any]) -> dict[str, Any]:
    kind = ServiceKind.parse(kind)
    if kind == ServiceKind.MCP:
        transport = str(raw.get("transport") or "streamable")
        if transport not in TRANSPORTS:
            raise Invalid(t("service.badTransport"))
        return {"url": http_url(raw.get("url"), t("service.mcpUrl")), "transport": transport}
    if kind == ServiceKind.REST:
        return {
            "base_url": http_url(raw.get("base_url"), "Base URL"),
            "spec_url": http_url(raw.get("spec_url"), t("service.openApiUrl"), required=False),
        }
    tls = str(raw.get("tls") or "plaintext")
    if tls not in grpc_up.TLS_MODES:
        raise Invalid(t("service.badSecurity"))
    discovery = str(raw.get("discovery") or "reflection")
    if discovery not in _DISCOVERY:
        raise Invalid(t("service.badDiscovery"))
    return {
        "address": grpc_address(raw.get("address")),
        "tls": tls,
        "discovery": discovery,
        "services": [],
    }
