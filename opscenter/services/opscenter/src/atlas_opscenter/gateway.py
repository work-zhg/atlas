"""系统接入（c4-model/opscenter/code-gateway.html）：运营中心碰各业务系统的唯一通道。

    SystemRegistry   有哪些系统、声明了哪几组能力（代码里定，systems.py）、地址（系统参数）
    OpsClient        一个系统的运营接口客户端：每次调用带上运营人员和幂等键，用这个系统的
                     运营密钥签名，统一超时；失败归成可以重做（连不上、超时、5xx）和被拒绝
    proxy_rule       运营控制台经「系统代理」直接调的接口白名单（应用目录、容量、系统参数、
                     系统任务、运行环境、技能市场、记忆作用域、数据平台的批次）。建租户、创建、删除、挡住入口
                     这些不在里面：只能经租户操作（tenants.py）按顺序做

★ 契约里没有读租户内容的接口 —— 「运营中心看不到租户内容」由各系统的运营接口保证，这里只是通道。
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, TypedDict
from uuid import UUID

import httpx
from atlas_opsapi import OperatorStamp, sign
from atlas_servicekit import internal_client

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

PREFIX = "/ops/v1"


class Capability(StrEnum):
    #: 用户中心专有：租户目录、应用目录
    USER_CENTER = "user_center"
    #: 存租户数据的系统必选：租户的创建、删除（业务系统不知道租户状态，没有挂起、恢复）
    LIFECYCLE = "lifecycle"
    #: 管共用设施的：份额和用量
    CAPACITY = "capacity"
    #: 系统参数（应用配置库）
    SETTINGS = "settings"
    #: 系统任务（定时任务库）
    JOBS = "jobs"
    #: 运行环境：沙箱模板（只有 Atlas）
    RUNTIME_ENV = "runtime_env"
    #: 技能市场（只有技能应用）
    SKILL_MARKET = "skill_market"
    #: 模型市场（只有模型平台）
    MODEL_MARKET = "model_market"
    #: 记忆作用域（产品自带的定义，只有记忆服务）
    MEMORY_SCOPES = "memory_scopes"
    #: 每天的同步与加工：批次、运行、重跑、补数据（只有数据平台）
    DATA_PIPELINE = "data_pipeline"
    #: 告警配置、当前和历史告警、静默、通知渠道（只有监控告警）
    ALERTING = "alerting"
    #: 按编号、服务、时间查日志（只有日志查询）
    LOG_QUERY = "log_query"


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
    #: 这个系统在运营中心里那个模块的数据编码（用户中心里授它的「全部」级别，access.py）
    module_code: str
    #: 开通时要等哪些系统先做完（新租户初始化的依赖，setup.SystemOrder 按它排）
    after: tuple[str, ...] = ()
    #: 可以不部署的系统：地址留空就当没有它，开通、关闭企业都跳过
    optional: bool = False
    #: 地址：每次用时现取（系统参数改了不用重启，systems.py）
    address: Callable[[], str] = field(default=lambda: "", compare=False, repr=False)

    @property
    def base_url(self) -> str:
        return self.address().rstrip("/")

    @property
    def deployed(self) -> bool:
        """★ 只有可选的系统认「地址留空」。别的系统地址空了是配错，要让调用失败：当成没部署的话，
        关闭企业会悄悄漏删它的数据。"""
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
        #: 有环、依赖了没登记的系统：这里就报错
        self.order = SystemOrder(entries)

    def all(self) -> list[SystemEntry]:
        return list(self._entries)

    def get(self, code: str) -> SystemEntry | None:
        return next((e for e in self._entries if e.code == code), None)

    def with_capability(self, cap: Capability) -> list[SystemEntry]:
        """部署了的，按登记顺序（挂起、删除时依次调）。"""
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
    """调一个系统失败。retryable：连不上、超时、5xx，可以重做；否则是对方明确拒绝，要人看。

    code、reason、details 是对方回的错误码、原话（不带「HTTP 4xx：」）和细节（如出错的字段）：
    要把拒绝的原因转述给人时用（自助注册）。
    """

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
    """用这个系统的运营密钥给请求签名：方法、路径、时间戳、请求体摘要、运营人员。一个系统一把密钥；
    验签的那边用的是同一份实现（atlas_opsapi.signature）。"""

    def __init__(self, keys: Mapping[str, bytes]) -> None:
        self._keys = keys

    def sign(
        self, system: str, method: str, url: httpx.URL, body: bytes, stamp: OperatorStamp
    ) -> dict[str, str]:
        key = self._keys.get(system)
        if not key:
            raise CallFailed(system, "没有配置这个系统的运营密钥", retryable=False)
        # ★ 签服务端验的那个：OpsGuard 验的是解码后的路径（request.url.path）加原样的查询串。
        #   签编码后的 raw_path 的话，路径里有中文、空格时两边对不上，一律 401
        signed = url.path + (f"?{url.query.decode()}" if url.query else "")
        return sign(key, method, signed, body, stamp=stamp)


class OpsClient:
    """调各系统的运营接口。一个进程一个，按系统复用连接。"""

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
        """原样转发：path 是 /ops/v1 之后的部分（如 /tenants/xxx/suspend）。不判状态码。"""
        entry = self.registry.get(system)
        if entry is None:
            raise CallFailed(system, "没有登记这个系统", retryable=False)
        if not entry.deployed:
            raise CallFailed(system, "这套环境没有部署这个系统", retryable=False)
        if not sent_as_is(path):
            # 会被 httpx 改写，签名发出去的就不是调用方给的那个路径了
            raise CallFailed(system, "路径里不能有点段、? 或 #", retryable=False)
        url = httpx.URL(f"{entry.base_url}{PREFIX}{path}", params=params)
        # 运营头（操作人、幂等键）随签名一起签
        headers = self._signer.sign(system, method, url, body, stamp)
        if body and content_type:
            headers["Content-Type"] = content_type
        try:
            resp = await self._http.request(method, url, content=body, headers=headers)
        except httpx.HTTPError as exc:
            raise CallFailed(system, f"连不上（{type(exc).__name__}）", retryable=True) from exc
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
        """JSON 调用：2xx 返回解析后的响应体；其余抛 CallFailed（5xx 可重做，4xx 是拒绝）。"""
        body = b"" if payload is None else json.dumps(payload, default=str).encode()
        reply = await self.request(system, method, path, body=body, params=params, stamp=stamp)
        if 200 <= reply.status < 300:
            return reply.json() if reply.body else None
        code, reason, details = _error(reply)
        raise CallFailed(
            system,
            f"HTTP {reply.status}：{reason}" if reason else f"HTTP {reply.status}",
            retryable=reply.status >= 500 or reply.status == 429,
            status=reply.status,
            code=code,
            reason=reason,
            details=details,
        )


def _error(reply: OpsReply) -> tuple[str | None, str | None, dict[str, Any]]:
    """→ (错误码, 原话, 细节)。中间某一层自己回的（不是统一格式）三项都没有。"""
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


# ───────────────────────────── 系统代理的白名单

_ANY = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
_READ = frozenset({"GET"})
_UUID = r"[0-9a-fA-F-]{36}"


@dataclass(frozen=True)
class ProxyRule:
    """放行一类请求。路径是 /ops/v1 之后的部分。"""

    methods: frozenset[str]
    path: re.Pattern[str]
    #: 管租户的事（改名额、到期，开通应用）：属于租户模块；其余属于这个系统自己的模块
    tenant_module: bool = False

    def covers(self, method: str, path: str) -> bool:
        return method in self.methods and self.path.match(path) is not None


def _rule(methods: frozenset[str], pattern: str, *, tenant_module: bool = False) -> ProxyRule:
    return ProxyRule(methods, re.compile(pattern), tenant_module)


#: 能力 → 放行哪些
_RULES: dict[Capability, list[ProxyRule]] = {
    Capability.USER_CENTER: [
        # 租户目录：只读，外加改名字 / 名额 / 到期、给租户开通应用。
        # 建、挡住、删、补发密码只经租户操作
        _rule(_READ, rf"^/tenants(/expired|/{_UUID}(/apps)?)?$", tenant_module=True),
        _rule(frozenset({"PATCH"}), rf"^/tenants/{_UUID}$", tenant_module=True),
        _rule(frozenset({"PUT"}), rf"^/tenants/{_UUID}/apps/{_UUID}$", tenant_module=True),
        # 应用目录：应用、凭据、操作码、菜单、数据编码、应用内置角色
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
    # 模型市场，加上平台级的参数写法（通用参数写成各家厂商的哪个字段，模型平台 shared/params.py）
    Capability.MODEL_MARKET: [
        _rule(_ANY, r"^/market(/.*)?$"),
        _rule(_READ, r"^/param-catalog$"),
        _rule(_ANY, r"^/param-styles(/[a-z0-9_-]+)?$"),
    ],
    # 初始化项的清单（只读），以及各系统自己的初始化内容（如 Atlas 通用助手的配置）
    Capability.LIFECYCLE: [
        _rule(_READ, r"^/tenant-setup$"),
        _rule(frozenset({"GET", "PUT"}), r"^/tenant-setup/[a-z0-9-]+$"),
    ],
    Capability.MEMORY_SCOPES: [_rule(_ANY, r"^/scopes(/.*)?$")],
    # 只有运行情况（行数、耗时、报错），没有业务数据；写操作是重跑、补数据、停掉补数据
    Capability.DATA_PIPELINE: [_rule(frozenset({"GET", "POST"}), r"^/pipeline(/.*)?$")],
    Capability.ALERTING: [_rule(_ANY, r"^/monitoring/.+$")],
    # 只有看：查日志不改任何东西
    Capability.LOG_QUERY: [_rule(_READ, r"^/logs/[a-z]+$")],
}


#: 系统代理里不可恢复的操作：要 Owner（其余写操作要读写，见 access.required_level）
_OWNER_RULES: dict[Capability, list[tuple[frozenset[str], re.Pattern[str]]]] = {
    Capability.USER_CENTER: [
        # 轮换应用凭据：接入方会立刻断开
        (frozenset({"POST"}), re.compile(rf"^/apps/{_UUID}/rotate-secret$")),
        # 删目录里的东西：删数据编码、角色会连带删掉授给人的权限
        (frozenset({"DELETE"}), re.compile(r"^/(operations|menus|data-types|roles)/.+$")),
    ],
    # 删市场模型：只能在没有企业添加时删，删了就没了；删参数写法同理（还有线路用着就删不掉）
    Capability.MODEL_MARKET: [
        (frozenset({"DELETE"}), re.compile(rf"^/market/models/{_UUID}$")),
        (frozenset({"DELETE"}), re.compile(r"^/param-styles/[a-z0-9_-]+$")),
    ],
    # 改告警配置、试运行、改通知渠道：一段 SQL 查得到所有企业的数，所以比值班的人（读写：静默、重发
    # 通知）高一级
    Capability.ALERTING: [
        (
            frozenset({"POST", "PUT", "DELETE"}),
            re.compile(r"^/monitoring/(configs|channels|preview|check)(/.*)?$"),
        )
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
    """httpx 会不会原样发出这个路径（path 是解码后的，进路由时 Starlette 已解过一次）。

    ★ httpx 构造 URL 时会改写路径：规整点段（/apps/../tenants/x → /tenants/x），把 ? # 之后的
      当成查询串和片段（/apps/..%23 解码成 /apps/..#，发出去的是 /ops/v1），把 %2f 当成 /。
      白名单按原样匹配、发出去的却是改写后的路径，就能带着运营签名直达白名单外的接口。
      所以只认一条：发出去的路径就是匹配过的那个，改写了的一律不转发（不逐个列举危险字符）。
    """
    try:
        url = httpx.URL(f"http://ops{path}")
    except httpx.InvalidURL:  # 换行等控制字符
        return False
    return url.path == path and not url.query and not url.fragment


def proxy_rule(entry: SystemEntry, method: str, path: str) -> ProxyRule | None:
    """放行它的那条规则；None = 不放行。

    ★ 会被改写的路径一律不放行（见 sent_as_is）：白名单只对原样发出的路径有意义。
    """
    if not sent_as_is(path):
        return None
    rules = (r for cap in entry.capabilities for r in _RULES.get(cap, []))
    return next((r for r in rules if r.covers(method.upper(), path)), None)
