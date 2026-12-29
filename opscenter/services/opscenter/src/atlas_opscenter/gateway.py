from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, TypedDict
from uuid import UUID

import httpx
from atlas_opsapi import OperatorStamp, sign
from atlas_servicekit import internal_client

from .i18n import t
from .order import SystemOrder
from .settings import OpsSettings

__all__ = [
    "CallFailed",
    "Capability",
    "OpsClient",
    "OpsReply",
    "ProxyRule",
    "RequestSigner",
    "SystemEntry",
    "SystemRegistry",
    "owner_only",
    "proxy_rule",
    "stamp_of",
]

logger = logging.getLogger(__name__)

PREFIX = "/ops/v1"


class Capability(StrEnum):
    USER_CENTER = "user_center"
    LIFECYCLE = "lifecycle"
    CAPACITY = "capacity"
    SETTINGS = "settings"
    JOBS = "jobs"
    RUNTIME_ENV = "runtime_env"
    SKILL_MARKET = "skill_market"
    MODEL_MARKET = "model_market"
    MEMORY_SCOPES = "memory_scopes"
    DATA_PIPELINE = "data_pipeline"
    ALERTING = "alerting"
    LOG_QUERY = "log_query"
    KEYS = "keys"


class SystemOut(TypedDict):
    code: str
    name: str
    capabilities: list[Capability]
    module: str
    after: list[str]


@dataclass(frozen=True)
class SystemEntry:
    code: str
    name: str
    capabilities: frozenset[Capability]
    module_code: str
    after: tuple[str, ...] = ()
    optional: bool = False
    address: Callable[[], str] = field(default=lambda: "", compare=False, repr=False)

    @property
    def base_url(self) -> str:
        return self.address().rstrip("/")

    @property
    def deployed(self) -> bool:
        return not self.optional or bool(self.base_url)

    def has(self, cap: Capability) -> bool:
        return cap in self.capabilities

    def view(self) -> SystemOut:
        return {
            "code": self.code,
            "name": self.name,
            "capabilities": sorted(self.capabilities),
            "module": self.module_code,
            "after": list(self.after),
        }


class SystemRegistry:
    def __init__(self, entries: list[SystemEntry]) -> None:
        codes = [e.code for e in entries]
        if len(set(codes)) != len(codes):
            raise ValueError(f"系统登记里有重复的编码：{codes}")
        if sum(e.has(Capability.USER_CENTER) for e in entries) != 1:
            raise ValueError("系统登记里要有且只有一个用户中心（能力 user_center）")
        self._entries = entries
        self.order = SystemOrder(entries)

    def all(self) -> list[SystemEntry]:
        return list(self._entries)

    def get(self, code: str) -> SystemEntry | None:
        return next((e for e in self._entries if e.code == code), None)

    def with_capability(self, cap: Capability) -> list[SystemEntry]:
        return [e for e in self._entries if e.has(cap) and e.deployed]

    @property
    def user_center(self) -> SystemEntry:
        return self.with_capability(Capability.USER_CENTER)[0]


@dataclass(frozen=True)
class OpsReply:
    status: int
    body: bytes
    content_type: str

    def json(self) -> Any:
        return json.loads(self.body or b"null")


class CallFailed(Exception):
    def __init__(
        self,
        system: str,
        message: str,
        *,
        retryable: bool,
        status: int | None = None,
        code: str | None = None,
        reason: str | None = None,
        details: dict[str, Any] | None = None,
    ):
        super().__init__(f"{system}：{message}")
        self.system = system
        self.message = message
        self.retryable = retryable
        self.status = status
        self.code = code
        self.reason = reason or message
        self.details = details or {}


class RequestSigner:
    def __init__(self, keys: Mapping[str, bytes]) -> None:
        self._keys = keys

    def sign(
        self, system: str, method: str, url: httpx.URL, body: bytes, stamp: OperatorStamp
    ) -> dict[str, str]:
        key = self._keys.get(system)
        if not key:
            raise CallFailed(system, t("call.noKey"), retryable=False)
        signed = url.path + (f"?{url.query.decode()}" if url.query else "")
        return sign(key, method, signed, body, stamp=stamp)


class OpsClient:
    def __init__(
        self,
        registry: SystemRegistry,
        settings: OpsSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.registry = registry
        self._signer = RequestSigner({k: v.encode() for k, v in settings.system_keys.items()})
        self._http = internal_client(
            "systems", timeout=settings.call_timeout_s, transport=transport
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def request(
        self,
        system: str,
        method: str,
        path: str,
        *,
        body: bytes = b"",
        content_type: str | None = "application/json",
        params: dict[str, Any] | None = None,
        stamp: OperatorStamp,
    ) -> OpsReply:
        entry = self.registry.get(system)
        if entry is None:
            raise CallFailed(system, t("call.notRegistered"), retryable=False)
        if not entry.deployed:
            raise CallFailed(system, t("call.notDeployed"), retryable=False)
        if not sent_as_is(path):
            raise CallFailed(system, t("request.badPath"), retryable=False)
        url = httpx.URL(f"{entry.base_url}{PREFIX}{path}", params=params)
        headers = self._signer.sign(system, method, url, body, stamp)
        if body and content_type:
            headers["Content-Type"] = content_type
        try:
            resp = await self._http.request(method, url, content=body, headers=headers)
        except httpx.HTTPError as exc:
            logger.warning("%s 连不上：%s %s：%r", system, method, path, exc)
            raise CallFailed(
                system, t("call.unavailable", entry_name=entry.name), retryable=True
            ) from exc
        return OpsReply(resp.status_code, resp.content, resp.headers.get("content-type", ""))

    async def call(
        self,
        system: str,
        method: str,
        path: str,
        payload: Any = None,
        *,
        stamp: OperatorStamp,
        params: dict[str, Any] | None = None,
    ) -> Any:
        body = b"" if payload is None else json.dumps(payload, default=str).encode()
        reply = await self.request(system, method, path, body=body, params=params, stamp=stamp)
        if 200 <= reply.status < 300:
            return reply.json() if reply.body else None
        code, reason, details = _error(reply)
        raise CallFailed(
            system,
            reason or t("call.noReason", status=reply.status),
            retryable=reply.status >= 500 or reply.status == 429,
            status=reply.status,
            code=code,
            reason=reason,
            details=details,
        )


def _error(reply: OpsReply) -> tuple[str | None, str | None, dict[str, Any]]:
    try:
        data = reply.json()
    except ValueError:
        return None, None, {}
    if not isinstance(data, dict):
        return None, None, {}
    return data.get("code"), data.get("message"), data.get("details") or {}


def stamp_of(
    operator_uuid: UUID | None,
    name: str | None,
    *,
    operation: UUID | None = None,
    idempotency_key: UUID | None = None,
) -> OperatorStamp:
    return OperatorStamp(
        operator_uuid=operator_uuid,
        operator_name=name or "",
        operation_uuid=operation,
        idempotency_key=idempotency_key,
    )


_ANY = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
_READ = frozenset({"GET"})
_UUID = r"[0-9a-fA-F-]{36}"


@dataclass(frozen=True)
class ProxyRule:
    methods: frozenset[str]
    path: re.Pattern[str]
    tenant_module: bool = False

    def covers(self, method: str, path: str) -> bool:
        return method in self.methods and self.path.match(path) is not None


def _rule(methods: frozenset[str], pattern: str, *, tenant_module: bool = False) -> ProxyRule:
    return ProxyRule(methods, re.compile(pattern), tenant_module)


_RULES: dict[Capability, list[ProxyRule]] = {
    Capability.USER_CENTER: [
        _rule(_READ, rf"^/tenants(/expired|/{_UUID}(/apps)?)?$", tenant_module=True),
        _rule(frozenset({"PATCH"}), rf"^/tenants/{_UUID}$", tenant_module=True),
        _rule(frozenset({"PUT"}), rf"^/tenants/{_UUID}/apps/{_UUID}$", tenant_module=True),
        _rule(_ANY, r"^/(apps|operations|menus|data-types|roles)(/.*)?$"),
    ],
    Capability.CAPACITY: [
        _rule(_READ, rf"^/(capacity|quotas|usage/{_UUID})$"),
        _rule(frozenset({"PUT"}), rf"^/quotas/(default|{_UUID})$"),
    ],
    Capability.SETTINGS: [_rule(_ANY, r"^/configs(/.*)?$")],
    Capability.JOBS: [_rule(_ANY, r"^/jobs(/.*)?$")],
    Capability.RUNTIME_ENV: [_rule(_ANY, r"^/sandbox-templates(/.*)?$")],
    Capability.SKILL_MARKET: [_rule(_ANY, r"^/market(/.*)?$")],
    Capability.MODEL_MARKET: [
        _rule(_ANY, r"^/market(/.*)?$"),
        _rule(_READ, r"^/param-catalog$"),
        _rule(_ANY, r"^/param-styles(/[a-z0-9_-]+)?$"),
    ],
    Capability.LIFECYCLE: [
        _rule(_READ, r"^/tenant-setup$"),
        _rule(frozenset({"GET", "PUT"}), r"^/tenant-setup/[a-z0-9-]+$"),
    ],
    Capability.MEMORY_SCOPES: [_rule(_ANY, r"^/scopes(/.*)?$")],
    Capability.DATA_PIPELINE: [_rule(frozenset({"GET", "POST"}), r"^/pipeline(/.*)?$")],
    Capability.ALERTING: [_rule(_ANY, r"^/monitoring/.+$")],
    Capability.LOG_QUERY: [_rule(_READ, r"^/logs/[a-z]+$")],
    Capability.KEYS: [_rule(_ANY, r"^/(keys|root)(/.*)?$")],
}


_OWNER_RULES: dict[Capability, list[tuple[frozenset[str], re.Pattern[str]]]] = {
    Capability.USER_CENTER: [
        (frozenset({"POST"}), re.compile(rf"^/apps/{_UUID}/rotate-secret$")),
        (frozenset({"DELETE"}), re.compile(r"^/(operations|menus|data-types|roles)/.+$")),
    ],
    Capability.MODEL_MARKET: [
        (frozenset({"DELETE"}), re.compile(rf"^/market/models/{_UUID}$")),
        (frozenset({"DELETE"}), re.compile(r"^/param-styles/[a-z0-9_-]+$")),
    ],
    Capability.ALERTING: [
        (
            frozenset({"POST", "PUT", "DELETE"}),
            re.compile(r"^/monitoring/(configs|channels|messengers|preview|check)(/.*)?$"),
        )
    ],
    Capability.KEYS: [
        (frozenset({"POST"}), re.compile(rf"^/keys/{_UUID}/(enable|disable)$")),
        (
            frozenset({"POST"}),
            re.compile(rf"^/keys/{_UUID}/versions/\d+/(schedule|cancel)-destroy$"),
        ),
        (frozenset({"POST"}), re.compile(r"^/root/rewrap$")),
        (frozenset({"POST", "PUT"}), re.compile(r"^/configs/.+$")),
    ],
}


def owner_only(entry: SystemEntry, method: str, path: str) -> bool:
    method = method.upper()
    return any(
        method in methods and pattern.match(path)
        for cap in entry.capabilities
        for methods, pattern in _OWNER_RULES.get(cap, [])
    )


def sent_as_is(path: str) -> bool:
    try:
        url = httpx.URL(f"http://ops{path}")
    except httpx.InvalidURL:
        return False
    return url.path == path and not url.query and not url.fragment


def proxy_rule(entry: SystemEntry, method: str, path: str) -> ProxyRule | None:
    if not sent_as_is(path):
        return None
    rules = (r for cap in entry.capabilities for r in _RULES.get(cap, []))
    return next((r for r in rules if r.covers(method.upper(), path)), None)
