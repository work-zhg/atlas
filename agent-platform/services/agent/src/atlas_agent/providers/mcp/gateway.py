from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

import httpx
from atlas_base import current_locale
from atlas_servicekit import ErrorBody, internal_client

from ...auth.employee import digital_employee_of
from ...caching import MISS, STALE_FOR_S, ExpiringCache
from ...errors import CapabilityUnavailable
from ...i18n import t
from ...outbound import outbound_headers
from .catalog import McpToolDef, McpUnavailable, ServerSnapshot
from .config import McpServerConfig
from .review import ReviewIndex

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ...settings import Settings

logger = logging.getLogger(__name__)

__all__ = [
    "AGENT_CLIENT",
    "AgentAccess",
    "GatewayCatalog",
    "GatewayRejected",
    "GatewayUnavailable",
    "McpGatewayClient",
    "agent_access",
    "delete_agent_key",
    "forget_access",
    "gateway_catalog",
    "make_mcp_catalog",
    "mcp_agent_access",
    "platform_catalog",
    "provision_service",
    "register_agent_key",
    "rename_agent_key",
    "reset_gateway_cache",
    "servers_in",
]

AGENT_CLIENT = "Agent"

_REDIS_KEY = "atlas:mcp:gateway:metadata"
_REDIS_TTL_S = 7 * 24 * 3600


class GatewayUnavailable(CapabilityUnavailable):
    system_fault = True


class GatewayRejected(GatewayUnavailable):
    pass


@dataclass(frozen=True)
class AgentAccess:
    key_id: str
    servers: Mapping[str, frozenset[str]] = field(default_factory=dict)
    key: str | None = None
    key_status: Literal["active", "blocked"] = "active"

    def allows(self, service: str) -> bool:
        return service in self.servers

    def tools_of(self, service: str) -> frozenset[str]:
        return self.servers.get(service, frozenset())

    def plus(self, servers: Mapping[str, frozenset[str]]) -> AgentAccess:
        return replace(self, servers={**self.servers, **servers})

    @classmethod
    def parse(cls, body: Mapping[str, Any]) -> AgentAccess:
        return cls(
            key_id=str(body["key_uid"]),
            servers={
                str(s["name"]): frozenset(s.get("tools") or ()) for s in body.get("servers") or ()
            },
            key=body.get("key"),
            key_status=body.get("status") or "active",
        )


class McpGatewayClient:
    transport: httpx.AsyncBaseTransport | None = None

    def __init__(self, base_url: str, *, timeout_s: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._timeout = timeout_s

    def service_url(self, name: str) -> str:
        return f"{self.base_url}/mcp/{name}"

    async def _request(
        self,
        method: str,
        path: str,
        *,
        missing_ok: bool = False,
        rejected: bool = False,
        **kw: Any,
    ) -> Any:
        try:
            async with internal_client(
                "mcpgateway", timeout=self._timeout, transport=McpGatewayClient.transport
            ) as http:
                r = await http.request(
                    method, f"{self.base_url}{path}", headers=outbound_headers(), **kw
                )
        except httpx.HTTPError as exc:
            raise GatewayUnavailable(t("mcp.gatewayDown", reason=type(exc).__name__)) from exc
        if r.status_code == 404 and missing_ok:
            return None
        if r.status_code >= 400:
            said = ErrorBody.read(r).message
            if rejected and r.status_code < 500:
                raise GatewayRejected(said)
            raise GatewayUnavailable(t("mcp.status", status_code=r.status_code, said=said))
        return r.json()

    async def metadata(self, names: Collection[str] = ()) -> list[dict[str, Any]]:
        params = {"names": ",".join(names)} if names else None
        body = await self._request("GET", "/internal/metadata", params=params, rejected=True)
        return list(body["services"])

    async def service(self, name: str) -> dict[str, Any] | None:
        found = await self._request("GET", f"/api/v1/services/{name}", missing_ok=True)
        return dict(found) if found is not None else None

    async def provision(self, spec: Mapping[str, Any], owner: UUID | str) -> bool:
        name = str(spec.get("name") or "")
        body = await self._request(
            "PUT",
            f"/internal/services/{name}",
            json={"owner_uid": str(owner), "service": dict(spec)},
            rejected=True,
        )
        return bool(body["created"])

    async def client_key(self, code: str) -> AgentAccess | None:
        body = await self._request(
            "GET",
            "/internal/client-keys",
            params={"client_type": AGENT_CLIENT, "client_code": code},
            missing_ok=True,
        )
        return AgentAccess.parse(body) if body is not None else None

    async def ensure_client_key(self, code: str, name: str, holder: UUID) -> AgentAccess:
        body = {
            "client_type": AGENT_CLIENT,
            "client_code": code,
            "name": name[:200],
            "holder_uid": str(holder),
        }
        return AgentAccess.parse(await self._request("POST", "/internal/client-keys", json=body))

    async def bind_client_keys(self, holders: Mapping[str, UUID]) -> Mapping[str, Any]:
        body = {
            "client_type": AGENT_CLIENT,
            "holders": {code: str(holder) for code, holder in holders.items()},
        }
        reply: Mapping[str, Any] = await self._request(
            "PUT", "/internal/client-keys/holders", json=body
        )
        return reply

    async def rename_client_key(self, code: str, name: str) -> None:
        body = {"client_type": AGENT_CLIENT, "client_code": code, "name": name[:200]}
        await self._request("PATCH", "/internal/client-keys", json=body)

    async def delete_client_key(self, code: str) -> None:
        await self._request(
            "DELETE",
            "/internal/client-keys",
            params={"client_type": AGENT_CLIENT, "client_code": code},
        )


def _ts(value: str | None) -> float | None:
    return datetime.fromisoformat(value).timestamp() if value else None


def _tool(server: str, raw: Mapping[str, Any]) -> McpToolDef:
    return McpToolDef(
        server=server,
        name=str(raw["name"]),
        description=str(raw.get("description") or ""),
        input_schema=dict(raw.get("input_schema") or {}),
        annotations=dict(raw["annotations"]) if raw.get("annotations") else None,
        digest=str(raw["digest"]),
        issues=tuple(raw.get("issues") or ()),
    )


def snapshot_of(meta: Mapping[str, Any]) -> ServerSnapshot:
    server = str(meta["name"])
    tools = tuple(_tool(server, tool) for tool in meta.get("tools") or ())
    previous = []
    for raw, current in zip(meta.get("tools") or (), tools, strict=True):
        before = raw.get("previous")
        previous.append(_tool(server, {"name": current.name, **before}) if before else current)
    return ServerSnapshot(
        server=server,
        tools=tools,
        content_hash=str(meta.get("content_hash") or ""),
        fetched_at=_ts(meta.get("fetched_at")) or 0.0,
        error=meta.get("fetch_error"),
        changed_at=_ts(meta.get("changed_at")),
        previous=tuple(previous),
        removed=tuple(meta.get("removed_tools") or ()),
    )


@dataclass
class GatewayCatalog:
    client: McpGatewayClient
    metadata: list[dict[str, Any]]
    _by_name: dict[str, dict[str, Any]] = field(init=False)

    def __post_init__(self) -> None:
        self._by_name = {str(m["name"]): m for m in self.metadata}

    def _config(self, meta: Mapping[str, Any]) -> McpServerConfig:
        return McpServerConfig(
            name=str(meta["name"]),
            url=self.client.service_url(str(meta["name"])),
            enabled=bool(meta.get("enabled")),
            call_timeout_s=meta.get("call_timeout_s"),
            review_required=bool(meta.get("review_required")),
        )

    def servers(self) -> list[McpServerConfig]:
        return [self._config(m) for m in self.metadata if m.get("enabled")]

    def all_servers(self) -> list[McpServerConfig]:
        return [self._config(m) for m in self.metadata]

    def server(self, name: str) -> McpServerConfig | None:
        meta = self._by_name.get(name)
        return self._config(meta) if meta is not None and meta.get("enabled") else None

    def snapshot(self, name: str) -> ServerSnapshot:
        meta = self._by_name.get(name)
        if meta is None or not meta.get("enabled"):
            raise McpUnavailable(t("mcp.notRegistered", name=repr(name)))
        return snapshot_of(meta)

    def cached(self, name: str) -> ServerSnapshot | None:
        meta = self._by_name.get(name)
        return snapshot_of(meta) if meta is not None else None

    def title(self, name: str) -> str:
        return str(self._by_name[name].get("display_name") or name)

    def purpose(self, name: str) -> str:
        return str(self._by_name[name].get("description") or "")

    def is_platform(self, name: str) -> bool:
        return bool(self._by_name[name].get("platform"))

    def public_access(self) -> dict[str, frozenset[str]]:
        return {
            str(m["name"]): frozenset(
                str(tool["name"]) for tool in m.get("tools") or () if not tool.get("issues")
            )
            for m in self.metadata
            if m.get("enabled") and m.get("visibility") == "public"
        }

    def plus(self, metadata: list[dict[str, Any]]) -> GatewayCatalog:
        return GatewayCatalog(self.client, [*self.metadata, *metadata])

    def platform_access(self) -> dict[str, frozenset[str]]:
        platform = {str(m["name"]) for m in self.metadata if m.get("platform")}
        return {name: tools for name, tools in self.public_access().items() if name in platform}

    def reviews(self) -> ReviewIndex:
        out: dict[str, dict[tuple[str, str], str]] = {}
        for meta in self.metadata:
            decisions: dict[tuple[str, str], str] = {}
            for tool in meta.get("tools") or ():
                if tool.get("status") == "rejected":
                    decisions[(str(tool["name"]), str(tool["digest"]))] = "rejected"
                elif tool.get("status") == "ok" and meta.get("review_required"):
                    decisions[(str(tool["name"]), str(tool["digest"]))] = "approved"
            out[str(meta["name"])] = decisions
        return out


type _Slot = tuple[str, tuple[str, ...], str]


class _MetadataCache:
    def __init__(self) -> None:
        self._rows: dict[_Slot, tuple[list[dict[str, Any]], float]] = {}

    def forget(self, tenant: str | None = None) -> None:
        if tenant is None:
            self._rows.clear()
        else:
            self._rows = {slot: row for slot, row in self._rows.items() if slot[:2] != (tenant, ())}

    async def get(
        self,
        client: McpGatewayClient,
        ttl_s: float,
        redis: RedisClient | None,
        names: tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        key = (_tenant_of_call(), names)
        slot = (*key, current_locale())
        row = self._rows.get(slot)
        if row is not None and time.monotonic() - row[1] < ttl_s:
            return row[0]
        value = row[0] if row is not None else None
        try:
            value = await client.metadata(names)
            await _write_copy(redis, key, value)
        except GatewayUnavailable:
            if value is None:
                value = await _read_copy(redis, key)
            if value is None:
                raise
            logger.warning("MCP 网关不可用，继续使用缓存的元数据")
        if len(self._rows) > 10_000:
            self._rows.clear()
        self._rows[slot] = (value, time.monotonic())
        return value


def _tenant_of_call() -> str:
    return outbound_headers().get("X-Tenant-Id", "")


def _copy_key(key: tuple[str, tuple[str, ...]]) -> str:
    tenant, names = key
    return ":".join([_REDIS_KEY, tenant, *([",".join(names)] if names else [])])


async def _write_copy(
    redis: RedisClient | None, key: tuple[str, tuple[str, ...]], value: list[dict[str, Any]]
) -> None:
    if redis is None:
        return
    try:
        await redis.set(_copy_key(key), json.dumps(value, ensure_ascii=False), ex=_REDIS_TTL_S)
    except Exception:
        logger.warning("写入 MCP 元数据缓存失败", exc_info=True)


async def _read_copy(
    redis: RedisClient | None, key: tuple[str, tuple[str, ...]]
) -> list[dict[str, Any]] | None:
    if redis is None:
        return None
    try:
        raw = await redis.get(_copy_key(key))
    except Exception:
        logger.warning("读取 MCP 元数据缓存失败", exc_info=True)
        return None
    return list(json.loads(raw)) if raw else None


_metadata = _MetadataCache()
_access: ExpiringCache[str, AgentAccess] = ExpiringCache(10_000)
_last: ExpiringCache[str, AgentAccess] = ExpiringCache(10_000)


def reset_gateway_cache() -> None:
    _metadata.forget()
    _access.clear()
    _last.clear()


async def gateway_catalog(
    base_url: str, *, ttl_s: float, redis: RedisClient | None
) -> GatewayCatalog:
    client = McpGatewayClient(base_url)
    return GatewayCatalog(client, await _metadata.get(client, ttl_s, redis))


async def agent_access(
    base_url: str,
    agent_id: UUID | str,
    *,
    name: str,
    holder: Callable[[UUID | str], Awaitable[UUID | None]] = digital_employee_of,
    ttl_s: float,
) -> AgentAccess:
    code = str(agent_id)
    if (hit := _access.get(code)) is not MISS:
        return hit
    client = McpGatewayClient(base_url)
    try:
        found = await client.client_key(code)
        if found is None:
            employee = await holder(agent_id)
            if employee is None:
                raise GatewayUnavailable(t("mcp.noEmployee"))
            found = await client.ensure_client_key(code, name, employee)
    except GatewayUnavailable:
        if (cached := _last.get(code)) is MISS:
            raise
        logger.warning("MCP 网关不可用，沿用上次取到的智能体 Key（%s）", code)
        return cached
    _last.put(code, found, STALE_FOR_S)
    _access.put(code, found, ttl_s)
    return found


def _gateway_url(settings: Settings) -> str:
    if not settings.mcp_gateway_url:
        raise GatewayUnavailable(t("mcp.noGateway"))
    return settings.mcp_gateway_url


async def make_mcp_catalog(settings: Settings, redis: RedisClient | None) -> GatewayCatalog:
    return await gateway_catalog(
        _gateway_url(settings), ttl_s=settings.mcp_metadata_ttl_s, redis=redis
    )


async def platform_catalog(
    settings: Settings, redis: RedisClient | None, names: Collection[str]
) -> GatewayCatalog:
    client = McpGatewayClient(_gateway_url(settings))
    rows = await _metadata.get(
        client, settings.mcp_metadata_ttl_s, redis, names=tuple(sorted(set(names)))
    )
    return GatewayCatalog(client, [m for m in rows if m.get("platform")])


async def mcp_agent_access(settings: Settings, agent_id: UUID | str, *, name: str) -> AgentAccess:
    return await agent_access(
        _gateway_url(settings), agent_id, name=name, ttl_s=settings.mcp_access_ttl_s
    )


async def provision_service(settings: Settings, spec: Mapping[str, Any], owner: UUID | str) -> bool:
    created = await McpGatewayClient(_gateway_url(settings)).provision(spec, owner)
    _metadata.forget(_tenant_of_call())
    return created


def forget_access(agent_id: UUID | str) -> None:
    _access.pop(str(agent_id))


async def register_agent_key(
    settings: Settings, agent_id: UUID | str, name: str, holder: UUID
) -> None:
    if not settings.mcp_gateway_url:
        return
    try:
        await McpGatewayClient(settings.mcp_gateway_url).ensure_client_key(
            str(agent_id), name, holder
        )
    except GatewayUnavailable as exc:
        logger.warning("建智能体 %s 时没能在 MCP 网关申请 Key（之后补申请）：%s", agent_id, exc)


async def rename_agent_key(settings: Settings, agent_id: UUID | str, name: str) -> None:
    if not settings.mcp_gateway_url:
        return
    try:
        await McpGatewayClient(settings.mcp_gateway_url).rename_client_key(str(agent_id), name)
    except GatewayUnavailable as exc:
        logger.info("同步智能体 Key 的名字失败（不影响使用）：%s", exc)


async def delete_agent_key(settings: Settings, agent_id: UUID | str) -> None:
    if not settings.mcp_gateway_url:
        return
    forget_access(agent_id)
    _last.pop(str(agent_id))
    try:
        await McpGatewayClient(settings.mcp_gateway_url).delete_client_key(str(agent_id))
    except GatewayUnavailable as exc:
        logger.warning(
            "删除智能体 %s 的 MCP Key 失败（请在 MCP 网关页面上删除）：%s", agent_id, exc
        )


def servers_in(tool_names: Iterable[str]) -> set[str]:
    from atlas_engine.contracts.mcp_naming import parse_tool_id

    return {p[0] for name in tool_names if (p := parse_tool_id(name)) is not None}
