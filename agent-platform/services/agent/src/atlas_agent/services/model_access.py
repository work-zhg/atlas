from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts.spec import ModelSpec

from ..providers.llm.model_platform import (
    AGENT_CLIENT,
    ClientKey,
    ModelAdmission,
    ModelEndpoint,
    ModelPlatformClient,
    ModelPlatformUnavailable,
    PlatformModel,
)
from ..repositories.service_model import cached_binding
from .service_models import PURPOSES, binding_problem

if TYPE_CHECKING:
    from atlas_engine.contracts.model import Model

    from ..providers.llm.model_builder import ModelBuilder
    from ..settings import Settings

__all__ = ["ModelChoices", "ModelManagement", "ModelResolver", "ResolvedModel"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedModel:
    entry: PlatformModel
    endpoint: ModelEndpoint

    @property
    def model(self) -> str:
        return self.entry.name

    def open(
        self, build: ModelBuilder, *, max_output: int, params: Mapping[str, Any] | None = None
    ) -> Model:
        spec = ModelSpec(self.entry.name, self.entry.known(params or {}), max_output)
        return build(spec, self.entry, self.endpoint)


class ModelResolver:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._platform = ModelPlatformClient(settings)

    async def resolve(
        self, agent_id: UUID | str, agent_name: str, models: Sequence[str]
    ) -> tuple[ClientKey, ModelEndpoint]:
        key = await self._platform.agent_key(agent_id, agent_name)
        ModelAdmission.admit_models(key, models)
        assert key.key is not None
        return key, ModelEndpoint.of_key(self._settings, key.key)

    async def sees_images(self, model: str) -> bool:
        if not model:
            return False
        try:
            catalog = await self._platform.current_catalog()
        except ModelPlatformUnavailable:
            logger.warning("模型管理平台不可用，按模型 %s 不能看图处理", model)
            return False
        return any(m.name == model and m.supports_vision for m in catalog)

    async def for_purpose(self, purpose: str) -> ResolvedModel | None:
        name = PURPOSES[purpose].name
        binding = await cached_binding(purpose)
        if binding is None:
            logger.info("平台服务「%s」还没有配置模型（service_model）", name)
            return None
        try:
            key = await self._platform.current_key(binding.client_type, binding.client_code)
        except ModelPlatformUnavailable as exc:
            logger.warning("平台服务「%s」取不到 Key：%s", name, exc)
            return None
        problem = binding_problem(key, binding)
        if problem is not None:
            logger.warning("平台服务「%s」用不了模型：%s", name, problem)
            return None
        assert key is not None and key.key is not None
        entry = key.get(binding.model)
        assert entry is not None
        return ResolvedModel(entry, ModelEndpoint.of_key(self._settings, key.key))

    @staticmethod
    async def purpose_configured(purpose: str) -> bool:
        return await cached_binding(purpose) is not None


@dataclass(frozen=True)
class ModelChoices:
    models: list[PlatformModel]
    key: ClientKey | None

    @property
    def assigned(self) -> bool:
        return self.key is not None and self.key.status == "active"


class ModelManagement:
    def __init__(self, settings: Settings) -> None:
        self._platform = ModelPlatformClient(settings)

    async def register_agent(self, agent_id: UUID | str, name: str) -> None:
        try:
            await self._platform.ensure(AGENT_CLIENT, str(agent_id), name)
        except ModelPlatformUnavailable as exc:
            logger.warning(
                "建智能体 %s 时没能在模型管理平台创建客户端 Key（之后补建）：%s", agent_id, exc
            )

    async def rename_agent(self, agent_id: UUID | str, name: str) -> None:
        try:
            await self._platform.rename(AGENT_CLIENT, str(agent_id), name)
        except ModelPlatformUnavailable as exc:
            logger.info("同步客户端 Key 的名字失败（不影响使用）：%s", exc)

    async def options(self, agent_id: UUID | None, agent_name: str = "") -> ModelChoices:
        key = await self._platform.agent_key(agent_id, agent_name) if agent_id else None
        if key is not None and key.status == "active":
            return ModelChoices(list(key.models), key)
        return ModelChoices(await self._platform.current_catalog(), key)
