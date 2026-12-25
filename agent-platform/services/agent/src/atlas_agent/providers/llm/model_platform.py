"""模型管理平台（agent-platform/doc/design/model-design.html）在 Atlas 这一侧。

    客户端 Key   每个智能体一把：客户端类型 Agent、客户端编码 = 智能体 id。建智能体时创建（幂等），
                 平台接入前建的智能体在编辑器、Run 开始时补建。
                 创建后「待分配」，管理员分配模型后可用
    可用模型     Key 的有效模型（平台算好的）：编辑器的下拉框、保存时的校验、Run 开始的检查都按它
    端点         这一次模型调用连哪、带什么 Key：模型网关（model_gateway_url）+ 客户端 Key
    检查         Run 开始（Native）、建会话（CLI）时：Key 可用、本轮用到的模型都在可用模型里

★ 调模型网关一律用 Anthropic Messages：线路是别的格式由网关转换（CLI 的 Claude Code 也只认
  这一种）。思考、档位、温度按意图原样发，按上游模型整理参数是网关的事。
★ 平台暂时不可用：沿用这个进程上次取到的 Key 和可用模型
  （最终由模型网关校验，旧 Key 失效会被拒绝）；
  从没取到过的才报暂时不可用。
★ 模型能用哪些与智能体的权限类型无关：同一个智能体对所有使用者一样。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, ClassVar, Literal
from urllib.parse import quote
from uuid import UUID

import httpx
from atlas_servicekit import ErrorBody, internal_client
from atlas_tenancy import TenantScope

from ...caching import MISS, STALE_FOR_S, ExpiringCache
from ...errors import CapabilityUnavailable
from ...outbound import outbound_headers

if TYPE_CHECKING:
    from ...settings import Settings

logger = logging.getLogger(__name__)

__all__ = [
    "AGENT_CLIENT",
    "ClientKey",
    "ModelAdmission",
    "ModelEndpoint",
    "ModelNotAllowed",
    "ModelPlatformClient",
    "ModelPlatformRejected",
    "ModelPlatformUnavailable",
    "PlatformModel",
    "PlatformParam",
    "reset_model_platform_cache",
]

#: 智能体的客户端类型（平台的 ATLAS_MODELGW_CLIENT_TYPES 里登记给应用 atlas）
AGENT_CLIENT = "Agent"


class ModelPlatformUnavailable(CapabilityUnavailable):
    """模型管理平台连不上，或平台回了错误。"""

    system_fault = True


class ModelPlatformRejected(ModelPlatformUnavailable):
    """平台明确拒绝了（4xx：企业没开通模型平台……）：重试也没用。

    ★ 是 ModelPlatformUnavailable 的子类：运行时各处照旧当「模型这一轮用不了」处理；开通初始化单独
      认它，记成跳过，不让开通一直重试（和 MCP 网关的 GatewayRejected 一样）。
    """


# ───────────────────────────── 平台给的数据


#: 一个模型参数的值
type ParamValue = str | int | float | bool
type ParamType = Literal["enum", "int", "float", "bool", "string"]


@dataclass(frozen=True)
class PlatformParam:
    """模型平台上这个模型登记的一个参数（编辑器按它显示表单；调用时只传登记了的 key）。"""

    key: str
    type: ParamType
    label: str
    description: str = ""
    #: 厂商私有的能力（只有这个模型认）：换了模型就不带
    custom: bool = False
    choices: tuple[Any, ...] = ()
    #: 枚举每个取值给人看的说法（通用参数才有）
    choice_labels: Mapping[str, str] = field(default_factory=dict)
    minimum: float | None = None
    maximum: float | None = None
    default: Any = None

    @classmethod
    def parse(cls, raw: Mapping[str, Any]) -> PlatformParam:
        return cls(
            key=str(raw["key"]),
            type=raw.get("type") or "string",
            label=str(raw.get("label") or raw["key"]),
            description=str(raw.get("description") or ""),
            custom=bool(raw.get("custom", False)),
            choices=tuple(raw.get("choices") or ()),
            choice_labels=dict(raw.get("choice_labels") or {}),
            minimum=raw.get("minimum"),
            maximum=raw.get("maximum"),
            default=raw.get("default"),
        )


@dataclass(frozen=True)
class PlatformModel:
    """平台上登记、可调用的一个模型（规格是登记时填的）。"""

    name: str
    display_name: str
    provider: str
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None
    #: 登记时标注能看图（图片输入）：开了浏览器的智能体据此给不给 computer use
    supports_vision: bool = False
    #: 支持哪些接口：chat 对话 / embedding 向量 / rerank 重排（智能体只用对话）
    interfaces: tuple[str, ...] = ("chat",)
    #: 登记的参数
    params: tuple[PlatformParam, ...] = ()
    #: public 全员可选 / private 授权后可选：替企业挑默认模型（新租户初始化）时只挑全员可选的
    visibility: str = "private"
    #: 平台按线路算的此刻状态：available / degraded（走备用线路）/ unavailable（调用会报错）
    status: str = "available"

    @property
    def reachable(self) -> bool:
        """此刻有能用的线路（走备用的也算）。"""
        return self.status != "unavailable"

    @property
    def chat(self) -> bool:
        return "chat" in self.interfaces

    @property
    def param_keys(self) -> frozenset[str]:
        return frozenset(p.key for p in self.params)

    @classmethod
    def parse(cls, raw: Mapping[str, Any]) -> PlatformModel:
        return cls(
            name=str(raw["name"]),
            display_name=str(raw.get("display_name") or raw["name"]),
            provider=str(raw.get("provider") or ""),
            max_input_tokens=raw.get("max_input_tokens"),
            max_output_tokens=raw.get("max_output_tokens"),
            supports_vision=bool(raw.get("supports_vision", False)),
            interfaces=tuple(str(i) for i in (raw.get("interfaces") or ("chat",))),
            params=tuple(
                PlatformParam.parse(p) for p in raw.get("params") or () if isinstance(p, Mapping)
            ),
            visibility=str(raw.get("visibility") or "private"),
            status=str(raw.get("status") or "available"),
        )


@dataclass(frozen=True)
class ClientKey:
    """一把客户端 Key 此刻的样子。

    status  pending_models  刚创建、还没分配模型
            active          可用：key 是原文，models 是有效模型
            blocked         被管理员停用
            no_models       分配的模型都不可用了（被删、停用）
    """

    client_type: str
    client_code: str
    name: str
    status: str
    key: str | None = None
    models: tuple[PlatformModel, ...] = field(default_factory=tuple)

    @property
    def usable(self) -> bool:
        return self.status == "active" and bool(self.key)

    def get(self, name: str) -> PlatformModel | None:
        return next((m for m in self.models if m.name == name), None)

    def allows(self, name: str) -> bool:
        return self.get(name) is not None

    def problem(self) -> str | None:
        """不可用的原因（给用户看）；可用为 None。"""
        who = f"智能体「{self.name}」" if self.client_type == AGENT_CLIENT else f"「{self.name}」"
        return {
            "pending_models": f"{who}还没有分配模型，请联系模型管理员在模型管理平台分配",
            "blocked": f"{who}的模型 Key 已被停用，请联系模型管理员",
            "no_models": f"{who}分配的模型都不可用了（已删除或暂时下线），请联系模型管理员重新分配",
        }.get(self.status)

    @classmethod
    def parse(cls, raw: Mapping[str, Any]) -> ClientKey:
        return cls(
            client_type=str(raw["client_type"]),
            client_code=str(raw["client_code"]),
            name=str(raw.get("name") or raw["client_code"]),
            status=str(raw["status"]),
            key=raw.get("key"),
            models=tuple(PlatformModel.parse(m) for m in raw.get("models") or ()),
        )


class ModelPlatformClient:
    """平台的接口：客户端 Key、可调用的模型。内网免令牌，X-Caller-App 随出站身份带上。"""

    #: 测试替换用（生产为 None，走真实网络）
    transport: ClassVar[httpx.AsyncBaseTransport | None] = None

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.model_platform_url.rstrip("/")
        self._timeout = settings.model_platform_timeout_s

    async def _call(
        self,
        method: str,
        path: str,
        *,
        json: Any = None,
        params: Mapping[str, str] | None = None,
    ) -> Any:
        """→ 响应体；404 为 None。"""
        try:
            async with internal_client(
                "modelgateway", timeout=self._timeout, transport=ModelPlatformClient.transport
            ) as http:
                r = await http.request(
                    method,
                    f"{self.base_url}{path}",
                    json=json,
                    params=params,
                    headers=outbound_headers(),
                )
        except httpx.HTTPError as exc:
            raise ModelPlatformUnavailable(f"模型管理平台暂时不可用：{type(exc).__name__}") from exc
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            said = ErrorBody.read(r).message
            if r.status_code < 500:
                raise ModelPlatformRejected(said)
            raise ModelPlatformUnavailable(f"模型管理平台返回 HTTP {r.status_code}：{said}")
        return r.json()

    async def ensure(self, client_type: str, client_code: str, name: str) -> ClientKey:
        """没有就建。补建的响应不带原文，再取一次（原文只有 credential 给）。"""
        if await self._call("PUT", _path(client_type, client_code), json={"name": name[:200]}):
            found = await self.get(client_type, client_code)
            if found is not None:
                return found
        raise ModelPlatformUnavailable(f"模型管理平台不认识客户端类型 {client_type}")

    async def get(self, client_type: str, client_code: str) -> ClientKey | None:
        found = await self._call("GET", f"{_path(client_type, client_code)}/credential")
        return ClientKey.parse(found) if found is not None else None

    async def rename(self, client_type: str, client_code: str, name: str) -> None:
        await self._call("PATCH", _path(client_type, client_code), json={"name": name[:200]})

    async def catalog(self) -> list[PlatformModel]:
        """本企业可调用的全部模型：平台按 X-Caller-App 认出是应用，给的是应用看的目录。"""
        return [PlatformModel.parse(m) for m in await self._call("GET", "/api/v1/models") or ()]

    # ------------------------------------------------------------------ 平台抖动时沿用上次的

    async def current_key(
        self, client_type: str, client_code: str, *, ensure_name: str | None = None
    ) -> ClientKey | None:
        """取最新的客户端 Key。ensure_name：平台上还没有就以这个名字补建（智能体用）。

        → None：平台上没有、也没让补建。
        平台不可用时沿用上次取到的，从没取到过抛 ModelPlatformUnavailable。
        """
        slot = (TenantScope.require(), client_type, client_code)
        try:
            found = await self.get(client_type, client_code)
            if found is None and ensure_name is not None:
                found = await self.ensure(client_type, client_code, ensure_name)
        except ModelPlatformUnavailable:
            if (cached := _last.get(slot)) is MISS:
                raise
            logger.warning("模型管理平台不可用，沿用上次取到的客户端 Key（%s:%s）", *slot[1:])
            return cached
        if found is not None:
            _last.put(slot, found, STALE_FOR_S)
        else:
            _last.pop(slot)
        return found

    async def agent_key(self, agent_id: UUID | str, name: str) -> ClientKey:
        """智能体的客户端 Key（没有就补建，「待分配」）。"""
        found = await self.current_key(AGENT_CLIENT, str(agent_id), ensure_name=name)
        assert found is not None
        return found

    async def current_catalog(self) -> list[PlatformModel]:
        """本租户在平台上已登记、可调用的全部模型（客户端 Key 还没分配时编辑器先列它们）。"""
        tenant = TenantScope.require()
        try:
            found = await self.catalog()
        except ModelPlatformUnavailable:
            if (cached := _last_catalog.get(tenant)) is MISS:
                raise
            logger.warning("模型管理平台不可用，沿用上次取到的模型列表")
            return cached
        _last_catalog.put(tenant, found, STALE_FOR_S)
        return found


def _path(client_type: str, client_code: str) -> str:
    return f"/api/v1/keys/clients/{quote(client_type, safe='')}/{quote(client_code, safe='')}"


#: (租户, 客户端类型, 编码) → 上次取到的。平台暂时不可用时沿用（最多 STALE_FOR_S）。
#: ★ 键里必须有租户：模型和客户端都属于租户，不同租户可以起同样的客户端编码
_last: ExpiringCache[tuple[UUID, str, str], ClientKey] = ExpiringCache(10_000)
#: 租户 → 上次取到的平台模型目录（模型属于租户，各看各的）
_last_catalog: ExpiringCache[UUID, list[PlatformModel]] = ExpiringCache(10_000)


def reset_model_platform_cache() -> None:
    _last.clear()
    _last_catalog.clear()


# ───────────────────────────── 端点与检查


@dataclass(frozen=True)
class ModelEndpoint:
    base_url: str
    api_key: str
    headers: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def of_key(cls, settings: Settings, key: str) -> ModelEndpoint:
        """模型网关 + 客户端 Key。"""
        return cls(settings.model_gateway_url, key)

    def for_session(self, session: UUID) -> ModelEndpoint:
        """告诉模型网关这次调用属于哪个会话：调用记录据此对得上会话；同一个会话按它粘在同一条线路上，
        提示词缓存接得上。不带的话网关只能按 Key 粘，调用记录也看不出是哪个会话的。"""
        return replace(self, headers={**self.headers, SESSION_HEADER: str(session)})


#: 模型网关认的会话头（atlas_modelgateway codecs.SESSION_HEADER）
SESSION_HEADER = "X-Session-Id"


class ModelNotAllowed(CapabilityUnavailable):
    """这一轮用到的模型用不了：Key 待分配、被停用，或模型不在可用模型里。

    ★ 和 MCP 工具不同：工具缺一个可以跳过，模型缺了这一轮就做不了 —— 本轮不开始，说明缺的是
      哪个模型、该找谁。
    """


class ModelAdmission:
    """运行前的准入核验：Key 可用，而且这一轮用到的模型都在 Key 的可用模型里。"""

    @staticmethod
    def admit_models(key: ClientKey, names: Sequence[str]) -> None:
        """Run 开始（Native）、建会话（ACP）时的检查。用不了抛 ModelNotAllowed（把问题一起说清楚）
        。
        """
        problem = key.problem()
        if problem is not None:
            raise ModelNotAllowed(problem)
        missing = [n for n in dict.fromkeys(names) if not key.allows(n)]
        if missing:
            who = f"智能体「{key.name}」" if key.client_type == AGENT_CLIENT else f"「{key.name}」"
            raise ModelNotAllowed(
                f"{who}没有分配模型 {', '.join(missing)}，请联系模型管理员分配，"
                "或换一个已分配的模型"
            )
        if not key.key:
            raise ModelNotAllowed("暂时取不到模型 Key，请稍后重试")
