from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from atlas_base import outbound_headers
from atlas_engine.runtime.models import build_chat_model

from atlas_agent.telemetry.model_callback import ModelSpanObserver

from ..providers.llm.model_platform import ModelEndpoint, PlatformModel

if TYPE_CHECKING:
    from .segment_data import Segment


def default_model_builder(
    model_spec: Any, *, base_url: str, api_key: str, headers: Mapping[str, str] | None = None
) -> Any:
    from ..settings import get_settings

    return build_chat_model(
        model_spec,
        base_url=base_url,
        api_key=api_key,
        request_timeout_s=get_settings().model_timeout_s,
        observers=[ModelSpanObserver()],
        headers={**(headers or {}), **outbound_headers()},
    )


@dataclass(frozen=True)
class RunModels:
    endpoint: ModelEndpoint
    models: Mapping[str, PlatformModel] = field(default_factory=dict)

    def entry(self, model: str) -> PlatformModel | None:
        return self.models.get(model)

    def sees_images(self, model: str) -> bool:
        entry = self.entry(model)
        return entry is not None and entry.supports_vision


def models_of(segment: Segment) -> RunModels:
    if segment.models is None:
        raise RuntimeError("这一段的模型还没解析：先过 CapabilityAssembly.with_models")
    return segment.models
