"""配置快照（c4-model/modelgateway/code-gateway-config.html）：调用路径上不查库。

账号、模型、线路、Key 由管理平台写，网关只读一份内存副本；管理平台改完按租户递增配置版本号，并发
跨副本通知（shared/notices.py）让各网关副本马上换新的。

★ 按租户分开加载与按租户独立版本号：
    认 Key       按全局唯一的摘要只查那一行（SystemReason.CREDENTIAL），查到就知道是哪个租户；
                 Key 版本变化或收到停用/删除/重置的通知时立即驱逐并单飞回源，绝不放行已吊销的 Key
    租户的配置   进入这个租户，加载它的模型、线路、账号；租户 A 改配置只刷新 A，别的租户不重拉解密
★ 三层保证改了会生效：通知（马上）→ 版本号（每秒看一次）→ 每份缓存最多用 5 分钟（管理平台写完库、
  没来得及加版本号就挂了的情况，前两层都收不到）。
★ 平台库暂时不可用时，用内存里最后一份继续服务；新改的配置等恢复后才生效。
★ 快照里只有账号密钥的 KMS 密文，转发时才经客户端库解密（缓存 5 分钟，kms.py）：KMS 上停用版本、
  去掉调用方 llm，最多晚 5 分钟生效，不用等配置变化。
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from atlas_lifecycle import Background
from atlas_notices import CatchUpReason, Notices, Signal
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..crypto import CipherError
from ..db.models import (
    GwAccount,
    GwApiKey,
    GwMarketAdoption,
    GwMarketModel,
    GwModel,
    GwParamStyle,
    GwRoute,
)
from ..kms import KmsSecret, ModelSecrets
from ..shared.kernel import (
    AccountRef,
    Egress,
    Format,
    ModelCaps,
    PlainSecret,
    Price,
    Route,
    Secret,
)
from ..shared.notices import CONFIG_CHANGED, KEYS_CHANGED
from ..shared.params import ParamStyle, resolve_style
from ..shared.sync import VERSION_KEY, VersionWatch

__all__ = [
    "VERSION_KEY",
    "ConfigSnapshot",
    "KeyEntry",
    "ModelEntry",
    "TenantConfig",
    "VersionWatch",
]

logger = logging.getLogger(__name__)

#: 一份缓存最多用这么久就重新加载，不管版本号变没变
_MAX_AGE_S = 300.0


@dataclass(frozen=True)
class KeyEntry:
    key_uuid: UUID
    tenant_uuid: UUID
    kind: str  # user / client
    status: str  # pending / active / blocked
    #: 这把 Key 此刻能用的模型（管理平台按授权算好）
    models: frozenset[str]
    name: str = ""
    expires_at: datetime | None = None
    monthly_budget: Decimal | None = None
    rpm: int | None = None


@dataclass(frozen=True)
class MarketQuota:
    """市场模型给这个企业的上限（按企业限流，gateway/market_limit.py）；None = 不限。"""

    rpm: int | None = None
    concurrency: int | None = None


@dataclass(frozen=True)
class ModelEntry:
    uuid: UUID
    tenant_uuid: UUID
    name: str
    display_name: str
    enabled: bool
    caps: ModelCaps
    price: Price
    routes: tuple[Route, ...] = ()
    description: str = ""
    #: own 本企业登记的 / market 从模型市场添加的（线路指向市场模型的上游）
    origin: str = "own"
    #: 市场模型给这个企业的上限（origin = market 时才有）
    market_quota: MarketQuota | None = None


@dataclass(frozen=True)
class TenantConfig:
    tenant_uuid: UUID
    version: str
    models: dict[str, ModelEntry] = field(default_factory=dict)


@dataclass
class _Cached:
    value: Any
    version: str
    at: float


class ConfigSnapshot:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        secrets: ModelSecrets,
        watch: VersionWatch,
        *,
        negative_ttl_s: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
        background: Background | None = None,
    ) -> None:
        self._sm = sessionmaker
        self._secrets = secrets
        self._watch = watch
        self._negative_ttl = negative_ttl_s
        self._tasks = background or Background()
        self._clock = clock
        self._keys: dict[str, _Cached] = {}
        self._tenants: dict[UUID, _Cached] = {}
        self._inflight_keys: dict[str, asyncio.Future[KeyEntry | None]] = {}
        self._reloading: set[Any] = set()

    # ── 跨副本通知 ─────────────────────────────────────────────────────

    def follow_changes(self, notices: Notices) -> None:
        """管理平台改了配置马上换新的。启动时登记一次；收不到通知时靠版本号兜底。"""

        async def config_changed(signal: Signal) -> None:
            self._watch.invalidate_poll()
            # 所有企业都要换：不当场全部重新加载，谁下次用到谁加载（版本号已经变了）
            for tenant_uuid in signal.uuids:
                if tenant_uuid in self._tenants:
                    self._reload_later(
                        ("tenant", tenant_uuid), self._refresh_tenant_now(tenant_uuid)
                    )

        async def keys_changed(signal: Signal) -> None:
            for digest in signal.ids:
                self._keys.pop(digest, None)
            self._watch.invalidate_poll()

        async def missed(_: CatchUpReason) -> None:
            # 可能漏掉了停用 Key 的通知：清空，下次用到重新认
            self._keys.clear()
            self._watch.invalidate_poll()

        notices.on(CONFIG_CHANGED, config_changed, catch_up=missed)
        notices.on(KEYS_CHANGED, keys_changed, catch_up=missed)

    def _fresh(self, cached: _Cached) -> bool:
        return self._clock() - cached.at < _MAX_AGE_S

    async def _refresh_tenant_now(self, tenant_uuid: UUID) -> None:
        version = await self._watch.tenant_version(tenant_uuid, tuple(self._tenants))
        await self._reload_tenant(tenant_uuid, version)

    # ── Key ────────────────────────────────────────────────────────────

    async def key_by_digest(self, digest: str) -> KeyEntry | None:
        version = await self._watch.key_version(tuple(self._tenants))
        hit = self._keys.get(digest)
        if hit is not None:
            if (
                hit.value is None
                and self._clock() - hit.at < self._negative_ttl
                and hit.version == version
            ):
                return None
            if hit.value is not None and hit.version == version and self._fresh(hit):
                return hit.value
        # 版本已变或未命中：按 digest 单飞同步重查这一行，杜绝已停用 / 已收回权限的 Key 被旧缓存放行
        existing = self._inflight_keys.get(digest)
        if existing is not None:
            return await asyncio.shield(existing)
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[KeyEntry | None] = loop.create_future()
        self._inflight_keys[digest] = fut
        try:
            with TenantScope.isolated():
                result = await self._reload_key(digest, version)
        except BaseException as exc:
            if not fut.done():
                fut.set_exception(exc)
                fut.exception()
            raise
        else:
            if not fut.done():
                fut.set_result(result)
            return result
        finally:
            if self._inflight_keys.get(digest) is fut:
                self._inflight_keys.pop(digest, None)

    async def _reload_key(self, digest: str, version: str) -> KeyEntry | None:
        try:
            entry = await self._load_key(digest)
        except Exception:
            stale = self._keys.get(digest)
            if stale is not None and stale.value is not None:
                logger.warning("重新加载 Key 失败，沿用上一份", exc_info=True)
                return stale.value
            raise
        if len(self._keys) > 100_000:
            self._keys.clear()
        self._keys[digest] = _Cached(entry, version, self._clock())
        return entry

    async def _load_key(self, digest: str) -> KeyEntry | None:
        # 还不知道是哪个租户：按全局唯一的摘要只查这一行
        with TenantScope.system(SystemReason.CREDENTIAL):
            async with self._sm() as session:
                row = await session.scalar(select(GwApiKey).where(GwApiKey.secret_digest == digest))
                if row is None:
                    # 客户端 Key 重置后，旧的再保留一会儿
                    row = await session.scalar(
                        select(GwApiKey).where(
                            GwApiKey.prev_digest == digest, GwApiKey.prev_until > datetime.now(UTC)
                        )
                    )
        if row is None:
            return None
        return KeyEntry(
            key_uuid=row.uuid,
            tenant_uuid=row.tenant_uuid,
            kind=row.key_type,
            status=row.status,
            models=frozenset(row.effective_models or []),
            name=row.label or row.name,
            expires_at=row.expires_at,
            monthly_budget=row.monthly_budget,
            rpm=row.rpm,
        )

    # ── 租户的模型、线路、账号 ───────────────────────────────────────────

    async def tenant(self, tenant_uuid: UUID) -> TenantConfig:
        version = await self._watch.tenant_version(tenant_uuid, tuple(self._tenants))
        hit = self._tenants.get(tenant_uuid)
        if hit is not None:
            if hit.version != version or not self._fresh(hit):
                self._reload_later(
                    ("tenant", tenant_uuid), self._reload_tenant(tenant_uuid, version)
                )
            return hit.value
        return await self._reload_tenant(tenant_uuid, version)

    async def model(self, tenant_uuid: UUID, name: str) -> ModelEntry | None:
        return (await self.tenant(tenant_uuid)).models.get(name)

    async def _reload_tenant(self, tenant_uuid: UUID, version: str) -> TenantConfig:
        try:
            config = await self._load_tenant(tenant_uuid, version)
        except Exception:
            stale = self._tenants.get(tenant_uuid)
            if stale is not None:
                logger.warning("重新加载租户 %s 的配置失败，沿用上一份", tenant_uuid, exc_info=True)
                return stale.value
            raise
        self._tenants[tenant_uuid] = _Cached(config, version, self._clock())
        return config

    async def _load_tenant(self, tenant_uuid: UUID, version: str) -> TenantConfig:
        with TenantScope.enter(tenant_uuid):
            async with self._sm() as session:
                models = list(await session.scalars(select(GwModel)))
                routes = list(await session.scalars(select(GwRoute)))
                accounts = {a.uuid: a for a in await session.scalars(select(GwAccount))}
                adoptions = list(await session.scalars(select(GwMarketAdoption)))
                # 写法是平台级的（不按租户过滤）：几行，随租户配置一起加载
                styles = {
                    s.code: ParamStyle(s.code, s.name, s.description, s.base, s.templates or {})
                    for s in await session.scalars(select(GwParamStyle))
                }
                market = (
                    {
                        m.uuid: m
                        for m in await session.scalars(
                            select(GwMarketModel).where(
                                GwMarketModel.uuid.in_([a.market_model_uuid for a in adoptions])
                            )
                        )
                    }
                    if adoptions
                    else {}
                )
        refs = {u: self._account(a) for u, a in accounts.items()}
        resolved: dict[str, ParamStyle | None] = {}

        def style(code: str) -> ParamStyle | None:
            if code not in resolved:
                resolved[code] = resolve_style(code, styles)
                if resolved[code] is None:
                    logger.error("参数写法 %s 不存在：用它的线路这次不传参数", code)
            return resolved[code]

        by_model: dict[UUID, list[Route]] = {}
        for r in routes:
            account = refs.get(r.account_uuid)
            if account is None:
                continue
            by_model.setdefault(r.model_uuid, []).append(
                Route(
                    uuid=r.uuid,
                    model="",
                    account=account,
                    upstream_model=r.upstream_model,
                    priority=r.priority,
                    weight=r.weight,
                    style=style(r.param_style),
                )
            )
        entries: dict[str, ModelEntry] = {}
        for m in models:
            entries[m.name] = ModelEntry(
                uuid=m.uuid,
                tenant_uuid=m.tenant_uuid,
                name=m.name,
                display_name=m.display_name or m.name,
                enabled=m.enabled,
                caps=ModelCaps.from_json(m.caps),
                price=Price.from_json(m.price),
                routes=tuple(replace(r, model=m.name) for r in by_model.get(m.uuid, [])),
                description=m.description,
            )
        # 从模型市场添加的：线路指向市场模型的上游，带上这个企业的上限（名字全平台唯一，不会撞）
        for a in adoptions:
            mm = market.get(a.market_model_uuid)
            if mm is None or mm.name in entries:
                continue
            entries[mm.name] = self._market_entry(tenant_uuid, mm, a, style(mm.param_style))
        return TenantConfig(tenant_uuid, version, entries)

    def _market_entry(
        self,
        tenant_uuid: UUID,
        mm: GwMarketModel,
        a: GwMarketAdoption,
        style: ParamStyle | None,
    ) -> ModelEntry:
        known = {f.value for f in Format}
        secret: Secret = (
            KmsSecret(self._secrets.kms, mm.secret_kms) if mm.secret_kms else PlainSecret("")
        )
        account = AccountRef(
            uuid=mm.uuid,
            provider=mm.provider,
            endpoints={Format(k): v for k, v in (mm.endpoints or {}).items() if v and k in known},
            secret=secret,
            egress=Egress(mm.egress),
            first_content_timeout_s=float(mm.first_content_timeout_s)
            if mm.first_content_timeout_s
            else None,
            enabled=True,
        )
        return ModelEntry(
            uuid=mm.uuid,
            tenant_uuid=tenant_uuid,
            name=mm.name,
            display_name=mm.display_name or mm.name,
            # 本企业没停用，市场也没停用（下架的照常用）
            enabled=a.enabled and mm.status != "disabled",
            caps=ModelCaps.from_json(mm.caps),
            price=Price.from_json(mm.price),
            routes=(Route(mm.uuid, mm.name, account, mm.upstream_model, 1, 1, style),),
            description=mm.description,
            origin="market",
            market_quota=MarketQuota(
                rpm=a.rpm_override if a.rpm_override is not None else mm.rpm,
                concurrency=(
                    a.concurrency_override if a.concurrency_override is not None else mm.concurrency
                ),
            ),
        )

    def _account(self, row: GwAccount) -> AccountRef:
        secret: Secret = PlainSecret("")
        enabled = row.enabled
        try:
            secret = self._secrets.account(row)
        except CipherError:
            logger.error("账号 %s（%s）的密钥（旧列）解不开，先不用它", row.name, row.uuid)
            enabled = False
        known = {f.value for f in Format}
        endpoints = {Format(k): v for k, v in (row.endpoints or {}).items() if v and k in known}
        return AccountRef(
            uuid=row.uuid,
            provider=row.provider,
            endpoints=endpoints,
            secret=secret,
            egress=Egress(row.egress),
            first_content_timeout_s=float(row.first_content_timeout_s)
            if row.first_content_timeout_s
            else None,
            enabled=enabled,
        )

    # ── 后台重新加载 ────────────────────────────────────────────────────

    def _reload_later(self, key: Any, coro: Any) -> None:
        if key in self._reloading:
            coro.close()
            return
        self._reloading.add(key)

        async def run() -> None:
            try:
                await coro
            except Exception:
                logger.warning("后台重新加载配置失败", exc_info=True)
            finally:
                self._reloading.discard(key)

        # 后台任务不继承请求的租户上下文：加载自己会进入需要的范围
        with TenantScope.isolated():
            self._tasks.spawn(run(), name="重新加载网关配置")

    def forget(self) -> None:
        """测试用：清空缓存并让下一次读取重新拉取版本号。"""
        self._keys.clear()
        self._tenants.clear()
        self._watch.invalidate_poll()
