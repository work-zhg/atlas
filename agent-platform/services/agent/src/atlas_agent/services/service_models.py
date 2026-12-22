"""平台服务用哪个模型（模型管理方案设计第 9 章）：会话标题、记忆补记、自动模式判断器
这类不属于某个智能体的调用。

    配置   service_model 表：每种用途一行 = 模型管理平台上的哪把客户端 Key（类型 + 编码）
           + 其中哪个模型。
           ★ 事先在平台上建好 Key、分配模型（管理员在页面上建，或平台的命令行 client-key ensure），
             再在这里配（管理接口 /v1/service-models 或命令行 service-model set）
    取用   resolve：读配置（进程内短时缓存）→ 问平台要这把 Key（平台不可用沿用上次的）→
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

from atlas_notices import CatchUpReason, Notices, Signal
from atlas_tenancy import TenantScope
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..caching import MISS, ExpiringCache
from ..db.models import ServiceModel
from ..db.session import fetch_one, get_sessionmaker
from ..errors import InvalidReference
from ..notices import SERVICE_MODEL_CHANGED
from ..providers.llm.model_platform import (
    ClientKey,
    ModelEndpoint,
    ModelPlatformUnavailable,
    client_key,
    key_endpoint,
)

if TYPE_CHECKING:
    from ..config import Settings

logger = logging.getLogger(__name__)

__all__ = [
    "PURPOSES",
    "ResolvedModel",
    "ServiceModelService",
    "follow_changes",
    "reset_service_model_cache",
    "resolve_service_model",
    "service_model_configured",
]

#: 用途 → 名称
PURPOSES: dict[str, str] = {
    "title": "会话标题",
    "memory_backfill": "记忆补记",
    "approval_judge": "自动模式判断器",
}

#: (租户, 用途) → 配置。★ 键里必须有租户：每个租户各配各的（service_model 是租户表）。
#: 改了配置，各副本收到 SERVICE_MODEL_CHANGED 马上清；没收到的最晚到它的兜底时间过期
_cache: ExpiringCache[tuple[UUID, str], ServiceModel | None] = ExpiringCache(10_000)


def reset_service_model_cache() -> None:
    _cache.clear()


def follow_changes(notices: Notices) -> None:
    """别的副本（或命令行）改了配置，这里马上用新的。应用启动时登记一次。"""

    async def changed(signal: Signal) -> None:
        for purpose in signal.ids:
            _cache.pop((TenantScope.require(), purpose))

    async def missed(_: CatchUpReason) -> None:
        _cache.clear()

    notices.on(SERVICE_MODEL_CHANGED, changed, catch_up=missed)


@dataclass(frozen=True)
class ResolvedModel:
    """平台功能这一次用哪个模型、怎么连。一律 Anthropic Messages（线路是别的格式由网关转换）。"""

    model: str
    endpoint: ModelEndpoint
    provider: str = "anthropic"


async def _binding(purpose: str) -> ServiceModel | None:
    slot = (TenantScope.require(), purpose)
    if (hit := _cache.get(slot)) is not MISS:
        return hit
    async with get_sessionmaker()() as session:
        found = await fetch_one(session, ServiceModel, ServiceModel.purpose == purpose)
    _cache.put(slot, found, SERVICE_MODEL_CHANGED.fallback_s)
    return found


async def resolve_service_model(settings: Settings, purpose: str) -> ResolvedModel | None:
    """→ None：没配置、Key 不可用、模型不在 Key 里，或平台不可用（调用方降级）。"""
    binding = await _binding(purpose)
    if binding is None:
        logger.info("平台服务「%s」还没有配置模型（service_model）", PURPOSES.get(purpose, purpose))
        return None
    try:
        key = await client_key(settings, binding.client_type, binding.client_code)
    except ModelPlatformUnavailable as exc:
        logger.warning("平台服务「%s」取不到 Key：%s", PURPOSES.get(purpose, purpose), exc)
        return None
    problem = _problem(key, binding)
    if problem is not None:
        logger.warning("平台服务「%s」用不了模型：%s", PURPOSES.get(purpose, purpose), problem)
        return None
    assert key is not None and key.key is not None
    return ResolvedModel(binding.model, key_endpoint(settings, key.key))


async def service_model_configured(purpose: str) -> bool:
    """配置了没有（不管现在能不能用）。

    resolve 返回 None 时用它区分「没配置」和「配了但现在用不了」—— 判断器对两者的处理不同。
    """
    return await _binding(purpose) is not None


def _problem(key: ClientKey | None, binding: ServiceModel) -> str | None:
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
    name = PURPOSES[purpose]
    if row is None:
        return ServiceModelView(purpose, name, None, None, None, False, "还没有配置")
    key = keys[row.client_type, row.client_code]
    problem = (
        f"模型管理平台暂时不可用：{key}"
        if isinstance(key, ModelPlatformUnavailable)
        else _problem(key, row)
    )
    return ServiceModelView(
        purpose, name, row.client_type, row.client_code, row.model, problem is None, problem
    )


class ServiceModelService:
    """管理接口与命令行：列出、设置、清除。设置、清除在调用方提交之后通知各副本。"""

    def __init__(self, session: AsyncSession, settings: Settings, notices: Notices) -> None:
        self._s = session
        self._settings = settings
        self._notices = notices

    async def list(self) -> list[ServiceModelView]:
        rows = {r.purpose: r for r in await self._s.scalars(select(ServiceModel))}
        keys: dict[tuple[str, str], ClientKey | ModelPlatformUnavailable | None] = {}
        # 逐个：不同的 Key 才各取一次，用途一共三个
        for slot in {(r.client_type, r.client_code) for r in rows.values()}:
            try:
                keys[slot] = await client_key(self._settings, *slot)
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
        key = await client_key(self._settings, client_type, client_code)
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
        if rows and (problem := _problem(key, next(iter(rows.values())))) is not None:
            raise InvalidReference(f"现在还用不了：{problem}。请先在模型管理平台上配好")
        # ★ 主键是自增 id，merge 认不出同一用途的已有行：按 purpose 找到就改，没有才插
        stmt = select(ServiceModel).where(ServiceModel.purpose.in_(rows))
        existing = {r.purpose: r for r in await self._s.scalars(stmt)}
        for purpose, row in rows.items():
            if (found := existing.get(purpose)) is None:
                self._s.add(row)
            else:
                found.client_type, found.client_code = client_type, client_code
                found.model, found.updated_by_uuid = model, actor
        await self._s.flush()
        for purpose in rows:
            self._notices.after_commit(self._s, SERVICE_MODEL_CHANGED, purpose)
        return [_view(p, row, {(client_type, client_code): key}) for p, row in rows.items()]

    async def clear(self, purpose: str) -> None:
        row = await fetch_one(self._s, ServiceModel, ServiceModel.purpose == purpose)
        if row is not None:
            await self._s.delete(row)
            await self._s.flush()
            self._notices.after_commit(self._s, SERVICE_MODEL_CHANGED, purpose)
