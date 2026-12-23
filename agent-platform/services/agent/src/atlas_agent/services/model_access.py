"""模型接入（c4-model/agent/code-model-access.html）。

    ModelResolver     运行时：取最新的客户端 Key、核验、拼端点；平台功能按用途取模型
    ModelManagement   管理面：建、改智能体时同步客户端 Key，编辑器里能选哪些模型

★ 模型全部经模型平台：这里不存供应商、线路，也不缓存 Key 之外的东西。平台抖动时沿用上次取到的
  （ModelPlatformClient.current_key），最终由模型网关兜底鉴权。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any
from uuid import UUID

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
    from ..config import Settings

__all__ = ["ModelChoices", "ModelManagement", "ModelResolver", "ResolvedModel"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedModel:
    """平台功能这一次用哪个模型、怎么连。一律 Anthropic Messages（线路是别的格式由网关转换）。"""

    model: str
    endpoint: ModelEndpoint
    provider: str = "anthropic"


class ModelResolver:
    """运行时的模型从哪来。"""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._platform = ModelPlatformClient(settings)

    async def resolve(
        self, agent_id: UUID | str, agent_name: str, models: Sequence[str]
    ) -> tuple[ClientKey, ModelEndpoint]:
        """这个智能体用这几个模型：取它的客户端 Key（没有就补建，「待分配」）并核验。

        用不了抛 ModelNotAllowed，平台连不上又没有上次的抛 ModelPlatformUnavailable。
        """
        key = await self._platform.agent_key(agent_id, agent_name)
        ModelAdmission.admit_models(key, models)
        assert key.key is not None
        return key, ModelEndpoint.of_key(self._settings, key.key)

    @staticmethod
    def via_gateway(model: Any) -> Any:
        """模型规格换成经模型网关的调用方式：一律 Anthropic 格式。思考、力度、温度按意图原样发，
        按上游模型整理参数是网关的事（agent-platform/doc/design/model-gateway-design.html §4）。"""
        return replace(model, provider="anthropic")

    async def sees_images(self, model: str) -> bool:
        """模型平台登记时标注了能看图。没标注的、平台从没取到过的，都按不能。"""
        if not model:
            return False
        try:
            catalog = await self._platform.current_catalog()
        except ModelPlatformUnavailable:
            logger.warning("模型管理平台不可用，按模型 %s 不能看图处理", model)
            return False
        return any(m.name == model and m.supports_vision for m in catalog)

    async def for_purpose(self, purpose: str) -> ResolvedModel | None:
        """→ None：没配置、Key 不可用、模型不在 Key 里，或平台不可用（调用方降级）。"""
        binding = await cached_binding(purpose)
        if binding is None:
            logger.info(
                "平台服务「%s」还没有配置模型（service_model）", PURPOSES.get(purpose, purpose)
            )
            return None
        try:
            key = await self._platform.current_key(binding.client_type, binding.client_code)
        except ModelPlatformUnavailable as exc:
            logger.warning("平台服务「%s」取不到 Key：%s", PURPOSES.get(purpose, purpose), exc)
            return None
        problem = binding_problem(key, binding)
        if problem is not None:
            logger.warning("平台服务「%s」用不了模型：%s", PURPOSES.get(purpose, purpose), problem)
            return None
        assert key is not None and key.key is not None
        return ResolvedModel(binding.model, ModelEndpoint.of_key(self._settings, key.key))

    @staticmethod
    async def purpose_configured(purpose: str) -> bool:
        """配置了没有（不管现在能不能用）。

        resolve 返回 None 时用它区分「没配置」和「配了但现在用不了」—— 判断器对两者的处理不同。
        """
        return await cached_binding(purpose) is not None


@dataclass(frozen=True)
class ModelChoices:
    """编辑器里能选的模型：Key 分配了模型就只有它们，还没分配（新建、待分配、停用）
    是平台上登记的全部。
    """

    models: list[PlatformModel]
    #: 智能体的客户端 Key；新建时没有
    key: ClientKey | None

    @property
    def assigned(self) -> bool:
        return self.key is not None and self.key.status == "active"


class ModelManagement:
    """管理面：客户端 Key 跟着智能体建、改名；给编辑器列能选的模型。"""

    def __init__(self, settings: Settings) -> None:
        self._platform = ModelPlatformClient(settings)

    async def register_agent(self, agent_id: UUID | str, name: str) -> None:
        """建智能体时创建客户端 Key。

        ★ 尽力而为：平台暂时不可用不挡住建智能体，编辑器、Run 开始时会补建。
        """
        try:
            await self._platform.ensure(AGENT_CLIENT, str(agent_id), name)
        except ModelPlatformUnavailable as exc:
            logger.warning(
                "建智能体 %s 时没能在模型管理平台创建客户端 Key（之后补建）：%s", agent_id, exc
            )

    async def rename_agent(self, agent_id: UUID | str, name: str) -> None:
        """智能体改名：同步客户端 Key 的名字（只影响平台页面上的展示，尽力而为）。"""
        try:
            await self._platform.rename(AGENT_CLIENT, str(agent_id), name)
        except ModelPlatformUnavailable as exc:
            logger.info("同步客户端 Key 的名字失败（不影响使用）：%s", exc)

    async def options(self, agent_id: UUID | None, agent_name: str = "") -> ModelChoices:
        """agent_id：编辑已有的智能体；新建时不给。平台不可用抛 ModelPlatformUnavailable。"""
        key = await self._platform.agent_key(agent_id, agent_name) if agent_id else None
        if key is not None and key.status == "active":
            return ModelChoices(list(key.models), key)
        return ModelChoices(await self._platform.current_catalog(), key)
