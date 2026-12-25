"""MCP 网关在 Atlas 这一侧：元数据、智能体的 Key 能用什么、目录。

    元数据       服务、工具定义都从网关读（网关是事实源，Atlas 不自己发现工具）。
                 进程内短时缓存 + Redis 里留一份：网关暂时不可用时，装配照样能从缓存造出工具
    智能体 Key   每个智能体一把（客户端类型 Agent、编码 = 智能体 id）：建智能体时申请，
                 网关接入前建的智能体在编辑器、Run 开始时补申请。网关给出这把 Key 此刻能用的
                 服务和工具（公开 + 授给它的），和数据面判权是同一份。
                 ★ 与智能体的权限类型无关：同一个智能体对所有使用者一样（同模型管理平台）
                 ★ Key 不进 Redis、不进日志：只活在内存和 MCP 客户端的传输层里
    GatewayCatalog  实现 McpCatalog：服务地址都是网关上的 /mcp/{服务名}

★ 平台登记的服务（全平台一份，如 teamflow）不在租户的元数据里：智能体配置里选不到，只有业务应用
  建会话时附带（thread.platform_services），那时按名字查。
★ 网关没有复核了：元数据里 review_required 恒为 False，不能用的工具（定义不合规、管理员停用）
  带 issues，Atlas 沿用原来的闸门代码。
★ 网关暂时不可用：沿用这个进程上次取到的 Key 和能用的工具（最终由网关判权）；从没取到过的才报
  暂时不可用。
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

import httpx
from atlas_servicekit import ErrorBody, internal_client

from ...caching import MISS, STALE_FOR_S, ExpiringCache
from ...errors import CapabilityUnavailable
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

#: 智能体的客户端类型（网关的 ATLAS_MCPGW_CLIENT_TYPES 里登记给应用 atlas）
AGENT_CLIENT = "Agent"

#: 后面接租户 uuid（元数据按租户各一份）
_REDIS_KEY = "atlas:mcp:gateway:metadata"
#: Redis 里那份的保留时间：网关长时间不可用时，过了这么久就不再用旧定义
_REDIS_TTL_S = 7 * 24 * 3600


class GatewayUnavailable(CapabilityUnavailable):
    """连不上 MCP 网关，或网关回了错误。"""

    system_fault = True


class GatewayRejected(GatewayUnavailable):
    """网关明确拒绝了（4xx：登记文件不对、企业没开通 MCP 网关……）：重试也没用。

    ★ 是 GatewayUnavailable 的子类：运行时各处照旧当「MCP 这一轮用不了」处理；开通初始化单独认它，
      记成跳过，不让开通一直重试。
    """


@dataclass(frozen=True)
class AgentAccess:
    """一个智能体的 MCP Key 此刻能用什么（网关算好的：公开服务 + 授给这把 Key 的）。"""

    #: Key 在用户中心的主体（事件、日志里标出是谁）
    subject: str
    #: 服务 → 能用的工具（已去掉停用、不合规的）
    servers: Mapping[str, frozenset[str]] = field(default_factory=dict)
    #: 原文；停用时为 None
    key: str | None = None
    key_status: Literal["active", "blocked"] = "active"

    def allows(self, service: str) -> bool:
        return service in self.servers

    def tools_of(self, service: str) -> frozenset[str]:
        return self.servers.get(service, frozenset())

    def plus(self, servers: Mapping[str, frozenset[str]]) -> AgentAccess:
        """再加上这几个服务（会话附带的平台服务：任何有效的 Key 都能用，网关不逐个列出）。"""
        return replace(self, servers={**self.servers, **servers})

    @classmethod
    def parse(cls, body: Mapping[str, Any]) -> AgentAccess:
        return cls(
            subject=str(body["key_uid"]),
            servers={
                str(s["name"]): frozenset(s.get("tools") or ()) for s in body.get("servers") or ()
            },
            key=body.get("key"),
            key_status=body.get("status") or "active",
        )


class McpGatewayClient:
    """网关的内部接口（/internal/*）。内网免令牌，身份请求头随出站身份透传。"""

    #: 测试替换用（生产为 None，走真实网络）
    transport: httpx.AsyncBaseTransport | None = None

    def __init__(self, base_url: str, *, timeout_s: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/")
        self._timeout = timeout_s

    def service_url(self, name: str) -> str:
        """Atlas 和 Pod 里的 CLI 连的地址：网关上的服务。"""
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
        """→ 响应体。missing_ok：404 返回 None（客户端 Key 还没有）；rejected：4xx 抛
        GatewayRejected（内容不对，不是暂时性的问题）。"""
        try:
            async with internal_client(
                "mcpgateway", timeout=self._timeout, transport=McpGatewayClient.transport
            ) as http:
                r = await http.request(
                    method, f"{self.base_url}{path}", headers=outbound_headers(), **kw
                )
        except httpx.HTTPError as exc:
            raise GatewayUnavailable(f"MCP 网关暂时不可用：{type(exc).__name__}") from exc
        if r.status_code == 404 and missing_ok:
            return None
        if r.status_code >= 400:
            said = ErrorBody.read(r).message
            if rejected and r.status_code < 500:
                raise GatewayRejected(said)
            raise GatewayUnavailable(f"MCP 网关返回 HTTP {r.status_code}：{said}")
        return r.json()

    async def metadata(self, names: Collection[str] = ()) -> list[dict[str, Any]]:
        """这个租户的全部服务；给了 names = 这几个，平台登记的也查（没有的不在里面）。"""
        params = {"names": ",".join(names)} if names else None
        body = await self._request("GET", "/internal/metadata", params=params, rejected=True)
        return list(body["services"])

    async def provision(self, spec: Mapping[str, Any], owner: UUID | str) -> bool:
        """替当前租户登记一个服务（登记文件的格式）。→ 这次新登记的（False = 已有，没改它）。"""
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

    async def ensure_client_key(self, code: str, name: str, owner: UUID | str) -> AgentAccess:
        body = {
            "client_type": AGENT_CLIENT,
            "client_code": code,
            "name": name[:200],
            "owner_uid": str(owner),
        }
        return AgentAccess.parse(await self._request("POST", "/internal/client-keys", json=body))

    async def rename_client_key(self, code: str, name: str) -> None:
        body = {"client_type": AGENT_CLIENT, "client_code": code, "name": name[:200]}
        await self._request("PATCH", "/internal/client-keys", json=body)

    async def delete_client_key(self, code: str) -> None:
        await self._request(
            "DELETE",
            "/internal/client-keys",
            params={"client_type": AGENT_CLIENT, "client_code": code},
        )


# ───────────────────────────── 元数据 → Atlas 的目录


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
    """网关的一个服务 → ServerSnapshot（装配、编辑器读它，不连网）。

    ★ previous 给全量的「上一版」：没变的工具上一版就是它自己，变了的用网关留下的那一版 ——
      和本地发现时 ServerSnapshot.previous 的含义一致（整份列表的上一版）。
    """
    server = str(meta["name"])
    tools = tuple(_tool(server, t) for t in meta.get("tools") or ())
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
    """McpCatalog 的网关实现：定义来自网关的元数据，装配时只读缓存、不连网。"""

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
        """含停用的（管理页列表要看见它们）。"""
        return [self._config(m) for m in self.metadata]

    def server(self, name: str) -> McpServerConfig | None:
        meta = self._by_name.get(name)
        return self._config(meta) if meta is not None and meta.get("enabled") else None

    def snapshot(self, name: str) -> ServerSnapshot:
        meta = self._by_name.get(name)
        if meta is None or not meta.get("enabled"):
            raise McpUnavailable(f"MCP 服务 {name!r} 未在 MCP 网关注册或已停用")
        return snapshot_of(meta)

    def cached(self, name: str) -> ServerSnapshot | None:
        meta = self._by_name.get(name)
        return snapshot_of(meta) if meta is not None else None

    def public_access(self) -> dict[str, frozenset[str]]:
        """公开服务 → 能用的工具（任何有效的 Key 都能用）。新建的智能体还没有 Key：只能选这些。"""
        return {
            str(m["name"]): frozenset(
                str(t["name"]) for t in m.get("tools") or () if not t.get("issues")
            )
            for m in self.metadata
            if m.get("enabled") and m.get("visibility") == "public"
        }

    def plus(self, metadata: list[dict[str, Any]]) -> GatewayCatalog:
        return GatewayCatalog(self.client, [*self.metadata, *metadata])

    def platform_access(self) -> dict[str, frozenset[str]]:
        """平台登记的服务 → 能用的工具。它们都是公开的，任何有效的 Key 都能用。"""
        platform = {str(m["name"]) for m in self.metadata if m.get("platform")}
        return {name: tools for name, tools in self.public_access().items() if name in platform}

    def reviews(self) -> ReviewIndex:
        """网关算好的复核状态 → ReviewIndex（review.review_status 据此得出同样的结论）。"""
        out: dict[str, dict[tuple[str, str], str]] = {}
        for meta in self.metadata:
            decisions: dict[tuple[str, str], str] = {}
            for t in meta.get("tools") or ():
                if t.get("status") == "rejected":
                    decisions[(str(t["name"]), str(t["digest"]))] = "rejected"
                elif t.get("status") == "ok" and meta.get("review_required"):
                    decisions[(str(t["name"]), str(t["digest"]))] = "approved"
            out[str(meta["name"])] = decisions
        return out


# ───────────────────────────── 缓存（进程内）


class _MetadataCache:
    """元数据：TTL 内直接用；过期了问网关，问不到就继续用上一份（进程内或 Redis 里的）。

    ★ 按租户各一份：网关按请求头里的租户给元数据，不能拿一个租户的给另一个
      租户用。按名字查的（会话附带的平台服务）和「这个租户的全部」分开放。
    ★ 与技能目录同一条规则：一个依赖暂时不可用，不该让所有挂了 MCP 的 Agent
      发不出消息 —— 调用时自会报错（§4.1）。
    """

    def __init__(self) -> None:
        #: (租户, 查的名字；空 = 全部) → (元数据, 取到的时刻)
        self._rows: dict[tuple[str, tuple[str, ...]], tuple[list[dict[str, Any]], float]] = {}

    def forget(self, tenant: str | None = None) -> None:
        """tenant=None：全部。刚替这个租户登记了服务（开通新租户）：下次重新取。
        按名字查的不用丢：替租户登记的不会是平台服务。"""
        if tenant is None:
            self._rows.clear()
        else:
            self._rows.pop((tenant, ()), None)

    async def get(
        self,
        client: McpGatewayClient,
        ttl_s: float,
        redis: RedisClient | None,
        names: tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        key = (_tenant_of_call(), names)
        row = self._rows.get(key)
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
        self._rows[key] = (value, time.monotonic())
        return value


def _tenant_of_call() -> str:
    """这次问网关带的租户（出站身份里的，没有就是当前租户上下文）：缓存按它分。"""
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
#: 智能体 id → 能用什么（ttl_s 内不重查）
_access: ExpiringCache[str, AgentAccess] = ExpiringCache(10_000)
#: 智能体 id → 上次取到的（网关暂时不可用时沿用，最多 STALE_FOR_S）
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
    base_url: str, agent_id: UUID | str, *, name: str, owner: UUID | str, ttl_s: float
) -> AgentAccess:
    """智能体的 Key 此刻能用什么。网关上还没有这把 Key 就补申请（owner = 主体的负责人）。

    网关不可用时沿用上次取到的；从没取到过抛 GatewayUnavailable（调用方决定跳过还是失败）。
    """
    code = str(agent_id)
    if (hit := _access.get(code)) is not MISS:
        return hit
    client = McpGatewayClient(base_url)
    try:
        found = await client.client_key(code)
        if found is None:
            found = await client.ensure_client_key(code, name, owner)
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
        raise GatewayUnavailable("没有配置 MCP 网关（MCP_GATEWAY_URL），用不了 MCP 工具")
    return settings.mcp_gateway_url


async def make_mcp_catalog(settings: Settings, redis: RedisClient | None) -> GatewayCatalog:
    """MCP 工具目录：服务、工具定义都来自 MCP 网关（读缓存）。"""
    return await gateway_catalog(
        _gateway_url(settings), ttl_s=settings.mcp_metadata_ttl_s, redis=redis
    )


async def platform_catalog(
    settings: Settings, redis: RedisClient | None, names: Collection[str]
) -> GatewayCatalog:
    """平台登记的这几个服务的目录；没登记的不在里面。

    ★ 只留平台登记的：租户自己的服务要在智能体上配、按 Key 授权，不能靠「会话附带」绕过去。
    """
    client = McpGatewayClient(_gateway_url(settings))
    rows = await _metadata.get(
        client, settings.mcp_metadata_ttl_s, redis, names=tuple(sorted(set(names)))
    )
    return GatewayCatalog(client, [m for m in rows if m.get("platform")])


async def mcp_agent_access(
    settings: Settings, agent_id: UUID | str, *, name: str, owner: UUID | str
) -> AgentAccess:
    """这个智能体的 Key 能用哪些服务和工具、Key 是什么。网关不可用抛 GatewayUnavailable。"""
    return await agent_access(
        _gateway_url(settings), agent_id, name=name, owner=owner, ttl_s=settings.mcp_access_ttl_s
    )


async def provision_service(settings: Settings, spec: Mapping[str, Any], owner: UUID | str) -> bool:
    """开通新租户时替当前租户登记一个服务（owner 成为所有者）。→ 这次新登记的。

    登记了就清掉这个租户的元数据缓存：紧接着建的智能体要能选上它。网关连不上抛 GatewayUnavailable；
    内容不对抛 GatewayRejected。
    """
    created = await McpGatewayClient(_gateway_url(settings)).provision(spec, owner)
    _metadata.forget(_tenant_of_call())
    return created


def forget_access(agent_id: UUID | str) -> None:
    """Key 刚被网关拒绝（可能刚重置）、授权刚改过：下次重新取。"""
    _access.pop(str(agent_id))


async def register_agent_key(
    settings: Settings, agent_id: UUID | str, name: str, owner: UUID | str
) -> None:
    """建智能体时申请 Key。★ 尽力而为：网关暂时不可用不挡住建智能体，编辑器、Run 开始时补申请。"""
    if not settings.mcp_gateway_url:
        return
    try:
        await McpGatewayClient(settings.mcp_gateway_url).ensure_client_key(
            str(agent_id), name, owner
        )
    except GatewayUnavailable as exc:
        logger.warning("建智能体 %s 时没能在 MCP 网关申请 Key（之后补申请）：%s", agent_id, exc)


async def rename_agent_key(settings: Settings, agent_id: UUID | str, name: str) -> None:
    """智能体改名：同步 Key 的名字（只影响网关页面上的展示，尽力而为）。"""
    if not settings.mcp_gateway_url:
        return
    try:
        await McpGatewayClient(settings.mcp_gateway_url).rename_client_key(str(agent_id), name)
    except GatewayUnavailable as exc:
        logger.info("同步智能体 Key 的名字失败（不影响使用）：%s", exc)


async def delete_agent_key(settings: Settings, agent_id: UUID | str) -> None:
    """删除（归档）智能体：删掉它的 Key（网关同时停用用户中心里的主体）。尽力而为。"""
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
