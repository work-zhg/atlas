from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from functools import partial
from typing import Any
from uuid import UUID

from atlas_redis import AtomicQuota, RedisClient, ScriptRegistry
from atlas_tenancy import TenantScope

from ..i18n import t
from ..shared.kernel import ErrorCategory, GatewayError, Interface, key_digest
from ..shared.months import month_start
from .config import ConfigSnapshot, KeyEntry, ModelEntry
from .market_limit import Lease, MarketLimiter

__all__ = ["Admission", "Grant", "QuotaGuard", "SpendBackfill", "SpendLoader", "key_digest"]

logger = logging.getLogger(__name__)

_SPEND_TTL_S = 40 * 86400

SpendLoader = Callable[[UUID, UUID, datetime], Awaitable[Decimal]]


@dataclass
class Grant:
    key: KeyEntry
    model: ModelEntry
    market_lease: Lease | None = None

    @property
    def tenant_uuid(self) -> UUID:
        return self.key.tenant_uuid


class SpendBackfill:
    def __init__(
        self,
        loader: SpendLoader,
        redis: Any | None,
        spent: dict[tuple[UUID, str], Decimal],
        backfilled: set[tuple[UUID, str]],
    ) -> None:
        self._loader = loader
        self._redis = redis
        self._spent = spent
        self._backfilled = backfilled
        self._inflight: dict[tuple[UUID, str], asyncio.Future[Decimal]] = {}

    async def load_month_spend(
        self,
        slot: tuple[UUID, str],
        tenant_uuid: UUID,
        month_start: datetime,
        *,
        redis_key: str | None,
    ) -> Decimal:
        existing = self._inflight.get(slot)
        if existing is not None:
            return await asyncio.shield(existing)
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Decimal] = loop.create_future()
        self._inflight[slot] = fut
        try:
            with TenantScope.isolated():
                loaded = await self._loader(tenant_uuid, slot[0], month_start)
            value = max(loaded, self._spent.get(slot, Decimal(0)))
            self._spent[slot] = value
            self._backfilled.add(slot)
            if redis_key is not None and self._redis is not None and hasattr(self._redis, "set"):
                try:
                    ok = await self._redis.set(redis_key, str(value), nx=True, ex=_SPEND_TTL_S)
                    if not ok:
                        raw = await self._redis.get(redis_key)
                        if raw is not None:
                            cur = Decimal(raw.decode() if isinstance(raw, bytes) else str(raw))
                            self._spent[slot] = value = max(cur, value)
                except Exception:
                    logger.warning("回填当月花费到网关状态失败", exc_info=True)
            if not fut.done():
                fut.set_result(value)
            return value
        except Exception:
            logger.warning("从平台库重建当月花费失败，暂按内存已知值判断", exc_info=True)
            fallback = self._spent.get(slot, Decimal(0))
            if not fut.done():
                fut.set_result(fallback)
            return fallback
        finally:
            if self._inflight.get(slot) is fut:
                self._inflight.pop(slot, None)


class QuotaGuard:
    def __init__(
        self,
        redis: Any | None,
        *,
        prefix: str = "modelgw",
        quota: AtomicQuota | None = None,
        spend_loader: SpendLoader | None = None,
    ) -> None:
        self._redis = redis
        self._prefix = prefix
        self._spent: dict[tuple[UUID, str], Decimal] = {}
        self._backfilled: set[tuple[UUID, str]] = set()
        self._backfill = (
            SpendBackfill(spend_loader, redis, self._spent, self._backfilled)
            if spend_loader is not None
            else None
        )
        if quota is not None:
            self._quota: AtomicQuota | None = quota
        elif isinstance(redis, RedisClient):
            self._quota = AtomicQuota(commands=redis, scripts=ScriptRegistry(redis), fail_open=True)
        else:
            self._quota = None

    @staticmethod
    def _month_window() -> tuple[str, datetime]:
        start = month_start(datetime.now(UTC))
        return start.strftime("%Y%m"), start.astimezone(UTC)

    @classmethod
    def _month(cls) -> str:
        return cls._month_window()[0]

    async def check_budget(self, key: KeyEntry) -> None:
        if key.monthly_budget is None:
            return
        spent = await self.spent(key.key_uuid, tenant_uuid=key.tenant_uuid)
        if spent >= key.monthly_budget:
            raise GatewayError(
                ErrorCategory.KEY_LIMIT,
                t("admit.budgetSpent", amount=key.monthly_budget),
            )

    async def consume_rpm(self, key: KeyEntry) -> None:
        if not key.rpm or self._redis is None:
            return
        minute = int(time.time() // 60)
        name = f"{self._prefix}:rpm:{key.key_uuid}:{minute}"
        if self._quota is not None:
            res = await self._quota.allow(
                name, limit=key.rpm, window_s=120, key_pattern="modelgw:rpm:*"
            )
            if not res.allowed:
                wait = 60 - int(time.time()) % 60
                raise GatewayError(
                    ErrorCategory.KEY_LIMIT,
                    t("admit.tooFast", count=key.rpm, wait=wait),
                    retry_after_s=wait,
                )
            return
        try:
            count = await self._redis.incr(name)
            if count == 1:
                await self._redis.expire(name, 120)
        except Exception:
            logger.warning("网关状态不可用，这次不数每分钟请求数", exc_info=True)
            count = 0
        if count > key.rpm:
            wait = 60 - int(time.time()) % 60
            raise GatewayError(
                ErrorCategory.KEY_LIMIT,
                t("admit.tooFast", count=key.rpm, wait=wait),
                retry_after_s=wait,
            )

    async def check(self, key: KeyEntry) -> None:
        await self.check_budget(key)
        await self.consume_rpm(key)

    async def spent(self, key: UUID, *, tenant_uuid: UUID | None = None) -> Decimal:
        month, month_start = self._month_window()
        slot = (key, month)
        if self._redis is not None:
            name = f"{self._prefix}:spend:{key}:{month}"
            try:
                raw = await self._redis.get(name)
            except Exception:
                logger.warning("网关状态不可用，预算按最后一次读到的花费判断", exc_info=True)
                return self._spent.get(slot, Decimal(0))
            if raw is not None:
                value = Decimal(raw.decode() if isinstance(raw, bytes) else str(raw))
                self._spent[slot] = value
                self._backfilled.add(slot)
                return value
            if self._backfill is not None and tenant_uuid is not None:
                return await self._backfill.load_month_spend(
                    slot, tenant_uuid, month_start, redis_key=name
                )
            self._spent[slot] = Decimal(0)
            return Decimal(0)
        if slot not in self._backfilled and self._backfill is not None and tenant_uuid is not None:
            return await self._backfill.load_month_spend(
                slot, tenant_uuid, month_start, redis_key=None
            )
        return self._spent.get(slot, Decimal(0))

    async def charge(self, key: UUID, cost: Decimal, *, tenant_uuid: UUID | None = None) -> None:
        if cost <= 0:
            return
        month, month_start = self._month_window()
        slot = (key, month)
        if self._redis is not None:
            name = f"{self._prefix}:spend:{key}:{month}"
            if self._quota is not None:
                add = partial(
                    self._quota.add_spend,
                    name,
                    cost,
                    ttl_s=_SPEND_TTL_S,
                    key_pattern="modelgw:spend:*",
                )
                if self._backfill is not None and tenant_uuid is not None:
                    res = await add(only_existing=True)
                    if res.missing:
                        await self._backfill.load_month_spend(
                            slot, tenant_uuid, month_start, redis_key=name
                        )
                        res = await add()
                else:
                    res = await add()
                known = self._spent.get(slot, Decimal(0)) + cost
                self._spent[slot] = known if res.total is None else res.total
                return
            if slot not in self._backfilled and self._backfill is not None and tenant_uuid:
                await self.spent(key, tenant_uuid=tenant_uuid)
            self._spent[slot] = self._spent.get(slot, Decimal(0)) + cost
            self._backfilled.add(slot)
            try:
                await self._redis.incrbyfloat(name, float(cost))
                await self._redis.expire(name, _SPEND_TTL_S)
            except Exception:
                logger.warning("网关状态不可用，这次花费只记在本实例", exc_info=True)
            return
        if slot not in self._backfilled and self._backfill is not None and tenant_uuid:
            await self.spent(key, tenant_uuid=tenant_uuid)
        self._spent[slot] = self._spent.get(slot, Decimal(0)) + cost
        self._backfilled.add(slot)


class Admission:
    def __init__(
        self, config: ConfigSnapshot, quota: QuotaGuard, market: MarketLimiter | None = None
    ) -> None:
        self.config = config
        self.quota = quota
        self.market = market or MarketLimiter(None)

    async def authenticate(self, secret: str | None) -> KeyEntry:
        if not secret:
            raise GatewayError(ErrorCategory.KEY_INVALID, t("admit.keyMissing"))
        key = await self.config.key_by_digest(key_digest(secret))
        if key is None:
            raise GatewayError(ErrorCategory.KEY_INVALID, t("admit.keyInvalid"))
        if key.status == "blocked":
            raise GatewayError(ErrorCategory.KEY_INVALID, t("admit.keyBlocked"))
        if key.expires_at is not None and key.expires_at <= datetime.now(UTC):
            raise GatewayError(ErrorCategory.KEY_INVALID, t("admit.keyExpired"))
        return key

    async def admit(
        self,
        secret: str | None,
        model: str,
        interface: Interface,
        *,
        consume_rpm: bool = True,
    ) -> Grant:
        key = await self.authenticate(secret)
        if key.status == "pending" or not key.models:
            raise GatewayError(ErrorCategory.MODEL_FORBIDDEN, t("admit.noModels"))
        if model not in key.models:
            raise GatewayError(
                ErrorCategory.MODEL_FORBIDDEN, t("admit.modelNotAllowed", model=model)
            )
        entry = await self.config.model(key.tenant_uuid, model)
        if entry is None:
            raise GatewayError(ErrorCategory.MODEL_FORBIDDEN, t("admit.modelNotFound", model=model))
        if not entry.enabled:
            raise GatewayError(ErrorCategory.MODEL_FORBIDDEN, t("admit.modelDisabled", model=model))
        if not entry.caps.serves(interface):
            raise GatewayError(
                ErrorCategory.BEYOND_CAPABILITY,
                t("admit.noInterface", model=model, interface=interface.label),
            )
        await self.quota.check_budget(key)
        grant = Grant(key, entry)
        if consume_rpm:
            await self.consume_rpm(grant)
        return grant

    async def consume_rpm(self, grant: Grant) -> None:
        grant.market_lease = await self.market.acquire(grant.tenant_uuid, grant.model)
        try:
            await self.quota.consume_rpm(grant.key)
        except GatewayError:
            await self.release(grant)
            raise

    async def release(self, grant: Grant) -> None:
        lease, grant.market_lease = grant.market_lease, None
        await self.market.release(lease)

    async def models_of(self, secret: str | None) -> list[ModelEntry]:
        key = await self.authenticate(secret)
        config = await self.config.tenant(key.tenant_uuid)
        return [m for name, m in sorted(config.models.items()) if name in key.models and m.enabled]

    async def settle(self, grant: Grant, cost: Decimal) -> None:
        try:
            await self.quota.charge(grant.key.key_uuid, cost, tenant_uuid=grant.tenant_uuid)
        except Exception:
            logger.exception("累加花费失败")
