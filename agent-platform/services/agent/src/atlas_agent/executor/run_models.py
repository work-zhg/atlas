from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import httpx
from atlas_base import outbound_headers
from atlas_engine.contracts.model import Model
from atlas_engine.contracts.spec import ModelSpec
from atlas_engine.runtime import ModelClient, ModelConnection
from atlas_servicekit import internal_client

from ..i18n import t
from ..providers.llm.model_platform import ModelEndpoint, ModelNotAllowed, PlatformModel
from ..telemetry.model_observer import ModelSpanObserver

if TYPE_CHECKING:
    from ..settings import Settings
    from .segment_data import Segment

__all__ = ["GatewayModels", "RunModels", "models_of"]

_LIMITS = httpx.Limits(max_connections=None, max_keepalive_connections=50)


class GatewayModels:
    def __init__(
        self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._settings = settings
        self._http = internal_client(
            "modelgateway",
            timeout=settings.model_timeout_s,
            transport=transport,
            limits=None if transport is not None else _LIMITS,
        )

    def __call__(
        self, spec: ModelSpec, entry: PlatformModel, endpoint: ModelEndpoint, *, window: int = 0
    ) -> Model:
        if not entry.usable:
            raise ModelNotAllowed(t("model.protocolUnsupported", model=entry.display_name))
        return ModelClient(
            spec,
            entry.traits(window=window),
            ModelConnection(
                self._http,
                endpoint.base_url,
                idle_s=self._settings.model_timeout_s,
                cache_ttl=self._settings.prompt_cache_ttl,
                headers={**endpoint.headers, **outbound_headers()},
            ),
            api_key=endpoint.api_key,
            observers=[ModelSpanObserver()],
        )

    async def aclose(self) -> None:
        await self._http.aclose()


@dataclass(frozen=True)
class RunModels:
    endpoint: ModelEndpoint
    models: Mapping[str, PlatformModel] = field(default_factory=dict)

    def entry(self, model: str) -> PlatformModel | None:
        return self.models.get(model)

    def require(self, model: str) -> PlatformModel:
        entry = self.entry(model)
        if entry is None:
            raise ModelNotAllowed(t("model.gone", model=model))
        return entry

    def sees_images(self, model: str) -> bool:
        entry = self.entry(model)
        return entry is not None and entry.supports_vision


def models_of(segment: Segment) -> RunModels:
    if segment.models is None:
        raise RuntimeError("这一段的模型还没解析：先过 CapabilityAssembly.with_models")
    return segment.models
