from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from atlas_engine.contracts.model import Model
    from atlas_engine.contracts.spec import ModelSpec

    from .model_platform import ModelEndpoint, PlatformModel

__all__ = ["ModelBuilder"]


class ModelBuilder(Protocol):
    def __call__(
        self, spec: ModelSpec, entry: PlatformModel, endpoint: ModelEndpoint, *, window: int = 0
    ) -> Model: ...
