from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, ClassVar, Literal
from urllib.parse import quote
from uuid import UUID

import httpx
from atlas_base import Text, spelled
from atlas_engine.contracts.model import ModelTraits
from atlas_engine.runtime import speaks
from atlas_servicekit import ErrorBody, internal_client
from atlas_tenancy import TenantScope

from ...caching import MISS, STALE_FOR_S, ExpiringCache
from ...errors import CapabilityUnavailable
from ...i18n import t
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

AGENT_CLIENT = "Agent"


class ModelPlatformUnavailable(CapabilityUnavailable):
    system_fault = True


class ModelPlatformRejected(ModelPlatformUnavailable):
    pass


type ParamValue = str | int | float | bool
type ParamType = Literal["enum", "int", "float", "bool", "string"]


@dataclass(frozen=True)
class PlatformParam:
    key: str
    type: ParamType
    label: str
    description: str = ""
    custom: bool = False
    choices: tuple[Any, ...] = ()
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
    name: str
    display_name: str
    provider: str
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None
    supports_vision: bool = False
    interfaces: tuple[str, ...] = ("chat",)
    params: tuple[PlatformParam, ...] = ()
    visibility: str = "private"
    status: str = "available"
    protocol: str = ""
    inline_notes: bool = False
    inline_tools: bool = False

    @property
    def reachable(self) -> bool:
        return self.status != "unavailable"

    @property
    def chat(self) -> bool:
        return "chat" in self.interfaces

    @property
    def usable(self) -> bool:
        return self.chat and speaks(self.protocol)

    @property
    def param_keys(self) -> frozenset[str]:
        return frozenset(p.key for p in self.params)

    def known(self, params: Mapping[str, Any]) -> dict[str, Any]:
        offered = {param.key: param for param in self.params}
        return {
            key: value
            for key, value in params.items()
            if (param := offered.get(key)) and (not param.choices or value in param.choices)
        }

    def traits(self, *, window: int = 0) -> ModelTraits:
        return ModelTraits(
            name=self.name,
            protocol=self.protocol,
            context_window=self.max_input_tokens or window,
            max_output=self.max_output_tokens or 0,
            vision=self.supports_vision,
            inline_notes=self.inline_notes,
            inline_tools=self.inline_tools,
        )

    @classmethod
    def parse(cls, raw: Mapping[str, Any]) -> PlatformModel:
        capabilities = raw.get("capabilities") or {}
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
            protocol=str(raw.get("protocol") or ""),
            inline_notes=bool(capabilities.get("inline_notes", False)),
            inline_tools=bool(capabilities.get("inline_tools", False)),
        )


@dataclass(frozen=True)
class ClientKey:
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

    @property
    def who(self) -> Text:
        if self.client_type == AGENT_CLIENT:
            return t("model.agentNamed", name=self.name)
        return t("model.named", name=self.name)

    def problem(self) -> Text | None:
        who = self.who
        return {
            "pending_models": t("model.noneAssigned", who=who),
            "blocked": t("model.keyBlocked", who=who),
            "no_models": t("model.allGone", who=who),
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
            raise ModelPlatformUnavailable(
                t("model.platformDown", reason=type(exc).__name__)
            ) from exc
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            said = ErrorBody.read(r).message
            if r.status_code < 500:
                raise ModelPlatformRejected(said)
            raise ModelPlatformUnavailable(
                t(
                    "model.status",
                    status_code=r.status_code,
                    said=said,
                )
            )
        return r.json()

    async def ensure(self, client_type: str, client_code: str, name: str) -> ClientKey:
        named = {"name": name[:200], "translations": spelled(name=name)}
        if await self._call("PUT", _path(client_type, client_code), json=named):
            found = await self.get(client_type, client_code)
            if found is not None:
                return found
        raise ModelPlatformUnavailable(t("model.unknownClientType", client_type=client_type))

    async def get(self, client_type: str, client_code: str) -> ClientKey | None:
        found = await self._call("GET", f"{_path(client_type, client_code)}/credential")
        return ClientKey.parse(found) if found is not None else None

    async def rename(self, client_type: str, client_code: str, name: str) -> None:
        await self._call("PATCH", _path(client_type, client_code), json={"name": name[:200]})

    async def catalog(self) -> list[PlatformModel]:
        return [PlatformModel.parse(m) for m in await self._call("GET", "/api/v1/models") or ()]

    async def current_key(
        self, client_type: str, client_code: str, *, ensure_name: str | None = None
    ) -> ClientKey | None:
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
        found = await self.current_key(AGENT_CLIENT, str(agent_id), ensure_name=name)
        assert found is not None
        return found

    async def current_catalog(self) -> list[PlatformModel]:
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


_last: ExpiringCache[tuple[UUID, str, str], ClientKey] = ExpiringCache(10_000)
_last_catalog: ExpiringCache[UUID, list[PlatformModel]] = ExpiringCache(10_000)


def reset_model_platform_cache() -> None:
    _last.clear()
    _last_catalog.clear()


@dataclass(frozen=True)
class ModelEndpoint:
    base_url: str
    api_key: str
    headers: Mapping[str, str] = field(default_factory=dict)

    @classmethod
    def of_key(cls, settings: Settings, key: str) -> ModelEndpoint:
        return cls(settings.model_gateway_url, key)

    @property
    def universal_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/universal"

    def for_session(self, session: UUID) -> ModelEndpoint:
        return replace(self, headers={**self.headers, SESSION_HEADER: str(session)})


SESSION_HEADER = "X-Session-Id"


class ModelNotAllowed(CapabilityUnavailable):
    pass


class ModelAdmission:
    @staticmethod
    def admit_models(key: ClientKey, names: Sequence[str]) -> None:
        problem = key.problem()
        if problem is not None:
            raise ModelNotAllowed(problem)
        missing = [n for n in dict.fromkeys(names) if not key.allows(n)]
        if missing:
            raise ModelNotAllowed(
                t(
                    "model.notAssigned",
                    who=key.who,
                    missing=missing,
                )
            )
        if not key.key:
            raise ModelNotAllowed(t("model.noKey"))
