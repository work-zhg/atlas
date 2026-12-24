"""平台服务用哪个模型（模型管理方案设计第 9 章）：会话标题、记忆补记、自动模式判断器
这类不属于某个智能体的调用。

    配置   service_model 表：每种用途一行 = 模型管理平台上的哪把客户端 Key（类型 + 编码）
           + 其中哪个模型。
           ★ 事先在平台上建好 Key、分配模型（管理员在页面上建，或平台的命令行 client-key ensure），
             再在这里配（管理接口 /v1/service-models 或命令行 service-model set）
    取用   ModelResolver.for_purpose（model_access.py）：读配置（进程内短时缓存）→ 问平台要这把
        Key（平台不可用沿用上次的）→
           模型在 Key 的可用模型里 → 模型网关 + Key 的端点

★ 平台功能出问题不该影响对话：取不到就返回 None，调用方降级（标题用问题截断、补记下次再做），
  原因记日志。
"""

from __future__ import annotations

import builtins
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_notices import Notices
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ServiceModel
from ..errors import InvalidReference
from ..notices import SERVICE_MODEL_CHANGED
from ..providers.llm.model_platform import ClientKey, ModelPlatformClient, ModelPlatformUnavailable
from ..repositories.service_model import (
    ServiceModelRepository,
    follow_changes,
    reset_service_model_cache,
)

if TYPE_CHECKING:
    from ..settings import Settings

logger = logging.getLogger(__name__)

__all__ = [
    "PURPOSES",
    "SERVICE_CLIENT_TYPE",
    "Purpose",
    "ServiceModelService",
    "binding_problem",
    "follow_changes",
    "reset_service_model_cache",
]


@dataclass(frozen=True)
class Purpose:
    name: str
    #: 在页面上给它选模型时，用模型管理平台上哪把「平台服务」客户端 Key（没有就按这个编码建）
    client_code: str
    #: 没配的时候这个功能怎么降级（给管理员看）
    without: str


#: 用途 → 名称、Key 编码、没配会怎样。加一种用途只改这里，页面按接口返回的显示
PURPOSES: dict[str, Purpose] = {
    "title": Purpose("会话标题", "session-title", "标题用第一句话截断"),
    "memory_backfill": Purpose("记忆补记", "memory-backfill", "对话里没记下的偏好不会补记"),
    "approval_judge": Purpose(
        "自动模式判断器", "approval-judge", "自动模式下要判断的操作一律转人工确认"
    ),
}
#: 平台服务的客户端 Key 在模型管理平台上的类型
SERVICE_CLIENT_TYPE = "Service"


def binding_problem(key: ClientKey | None, binding: ServiceModel) -> str | None:
    if key is None:
        return f"模型管理平台上没有客户端 Key {binding.client_type}:{binding.client_code}"
    if (why := key.problem()) is not None:
        return why
    if not key.allows(binding.model):
        return (
            f"客户端 Key {binding.client_type}:{binding.client_code} 没有分配模型 {binding.model}"
        )
    return None


@dataclass(frozen=True)
class ServiceModelView:
    purpose: str
    name: str
    #: 没配会怎样；在页面上配的时候用哪把 Key
    without: str
    default_client_type: str
    default_client_code: str
    client_type: str | None
    client_code: str | None
    model: str | None
    #: 现在能不能用；不能用的原因
    ready: bool
    problem: str | None


def _view(
    purpose: str,
    row: ServiceModel | None,
    keys: Mapping[tuple[str, str], ClientKey | ModelPlatformUnavailable | None],
) -> ServiceModelView:
    p = PURPOSES[purpose]
    fixed = (purpose, p.name, p.without, SERVICE_CLIENT_TYPE, p.client_code)
    if row is None:
        return ServiceModelView(*fixed, None, None, None, False, "还没有配置")
    key = keys[row.client_type, row.client_code]
    problem = (
        f"模型管理平台暂时不可用：{key}"
        if isinstance(key, ModelPlatformUnavailable)
        else binding_problem(key, row)
    )
    return ServiceModelView(
        *fixed, row.client_type, row.client_code, row.model, problem is None, problem
    )


class ServiceModelService:
    """管理接口与命令行：列出、设置、清除。设置、清除在调用方提交之后通知各副本。"""

    def __init__(self, session: AsyncSession, settings: Settings, notices: Notices) -> None:
        self._s = session
        self._repo = ServiceModelRepository(session)
        self._settings = settings
        self._notices = notices

    async def list(self) -> list[ServiceModelView]:
        rows = await self._repo.list()
        keys: dict[tuple[str, str], ClientKey | ModelPlatformUnavailable | None] = {}
        # 逐个：不同的 Key 才各取一次，用途一共三个
        for slot in {(r.client_type, r.client_code) for r in rows.values()}:
            try:
                keys[slot] = await ModelPlatformClient(self._settings).current_key(*slot)
            except ModelPlatformUnavailable as exc:
                keys[slot] = exc
        return [_view(purpose, rows.get(purpose), keys) for purpose in PURPOSES]

    async def set(
        self,
        purpose: str,
        *,
        client_type: str,
        client_code: str,
        model: str,
        actor: UUID | None,
    ) -> ServiceModelView:
        [view] = await self.set_many(
            [purpose], client_type=client_type, client_code=client_code, model=model, actor=actor
        )
        return view

    async def set_many(
        self,
        purposes: Sequence[str],
        *,
        client_type: str,
        client_code: str,
        model: str,
        actor: UUID | None,
    ) -> builtins.list[ServiceModelView]:
        """这几个用途都用这把 Key 的这个模型。

        ★ 要求平台上已经有这把 Key、并分配了这个模型：配错了当场报，不等到用时才发现。
        """
        for purpose in purposes:
            if purpose not in PURPOSES:
                raise InvalidReference(f"不认识的用途：{purpose}", purpose=purpose)
        key = await ModelPlatformClient(self._settings).current_key(client_type, client_code)
        rows = {
            purpose: ServiceModel(
                purpose=purpose,
                client_type=client_type,
                client_code=client_code,
                model=model,
                updated_by_uuid=actor,
            )
            for purpose in purposes
        }
        if rows and (problem := binding_problem(key, next(iter(rows.values())))) is not None:
            raise InvalidReference(f"现在还用不了：{problem}。请先在模型管理平台上配好")
        await self._repo.save(rows.values())
        for purpose in rows:
            self._notices.after_commit(self._s, SERVICE_MODEL_CHANGED, purpose)
        return [_view(p, row, {(client_type, client_code): key}) for p, row in rows.items()]

    async def clear(self, purpose: str) -> None:
        if await self._repo.delete(purpose):
            self._notices.after_commit(self._s, SERVICE_MODEL_CHANGED, purpose)
