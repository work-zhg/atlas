"""管理平台的定时任务（atlas_jobs 实例任务；接 Redis 时加轻量互斥，多副本不重复探测与刷库）。

    AccountCheck     每 5 分钟：网关标了异常的账号按已配线路测一次，好了就解除；
                     能查余额的账号顺带查余额，低于提醒线的在账号列表顶部标出来。
                     模型市场的模型（上游也按账号记异常，平台级、不在 gw_account 里）同样巡检
    KeyRefresh       每 5 分钟：重算用户 Key 的有效模型 —— 用户中心那边的变化（调部门、被停用、
                     授权变了）没有通知，只能定期重算
    CallRetentionJob    每天：调用记录保留期之外的分区整块删掉
    KmsRewrap        每天：KMS 轮换出新版本以后，把账号密钥、客户端 Key 原文的密文换成主版本加密的
                     （明文不出 KMS）；账号的换了就让网关重新加载配置，旧版本才会没人用

★ 跨租户的固定写法（TenantSweep）：先在系统范围里只取 (待办, 租户)，再逐条进入各自的租户处理。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from atlas_jobs import Job, JobContext, NoParams
from atlas_kmsclient import RewrapJob
from atlas_tenancy import SystemReason, TenantScope, TenantSweep
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .accounts import AccountService
from .db.models import GwAccount, GwApiKey, GwMarketModel
from .keys import KeyService
from .kms import ModelSecrets
from .market import MarketService
from .notify import ConfigNotifier
from .perms import Permissions, SubjectsCache
from .provider import ProviderCatalog
from .registry import ModelRegistry
from .shared.health import RouteHealth
from .shared.partitions import PartitionKeeper
from .shared.upstream import AddressGuard, UpstreamClient

__all__ = ["AccountCheck", "CallRetentionJob", "KeyRefresh", "KmsRewrap"]

logger = logging.getLogger(__name__)

#: 重算有效模型一批多少把 Key
_REFRESH_BATCH = 500


async def _try_job_lock(redis: Any | None, name: str, *, ttl_s: int) -> bool:
    """多副本互斥：同周期只有一个副本跑巡检；无 Redis 或不可达时退回各自执行（幂等）。"""
    if redis is None or not hasattr(redis, "set"):
        return True
    try:
        ok = await redis.set(f"modelgw:joblock:{name}", "1", nx=True, ex=max(ttl_s, 1))
        return bool(ok)
    except Exception:
        logger.warning("获取定时任务互斥锁失败，退回本实例直接执行：%s", name, exc_info=True)
        return True


class AccountCheck(Job):
    type = "modelgateway.account_check"
    description = "检查异常账号、查余额"

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        *,
        secrets: ModelSecrets,
        catalog: ProviderCatalog,
        guard: AddressGuard,
        health: RouteHealth,
        client: UpstreamClient,
        redis: Any | None = None,
        lock_ttl_s: int = 240,
    ) -> None:
        self._sm = sessionmaker
        self._secrets = secrets
        self._catalog = catalog
        self._guard = guard
        self._health = health
        self._client = client
        self._redis = redis
        self._lock_ttl_s = lock_ttl_s

    def _service(self, session: AsyncSession) -> AccountService:
        return AccountService(
            session,
            secrets=self._secrets,
            catalog=self._catalog,
            guard=self._guard,
            health=self._health,
        )

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        if not await _try_job_lock(self._redis, self.type, ttl_s=self._lock_ttl_s):
            return
        abnormal = await self._abnormal()

        async def fetch() -> list[tuple[UUID, UUID]]:
            async with self._sm() as session:
                rows = await session.execute(
                    select(
                        GwAccount.uuid, GwAccount.tenant_uuid, GwAccount.provider, GwAccount.enabled
                    )
                )
                return [
                    (uuid, tenant)
                    for uuid, tenant, provider, enabled in rows
                    if enabled and (uuid in abnormal or self._catalog.spec(provider).balance_url)
                ]

        async def handle(account_uuid: UUID) -> None:
            async with self._sm() as session:
                service = self._service(session)
                row = await service.get(account_uuid)
                ref = service.ref(row)
                if account_uuid in abnormal:
                    result = await service.probe(ref, self._client)
                    await service.record_check(row, result)
                    if result.ok:
                        logger.info("账号 %s（%s）恢复了，解除异常", row.name, row.uuid)
                else:
                    balance = await self._catalog.dialect(row.provider).balance(
                        ref, self._client.client(ref.egress)
                    )
                    if balance is not None:
                        row.balance, row.balance_at = balance, datetime.now(UTC)
                        if row.balance_alert is not None and balance < row.balance_alert:
                            logger.warning(
                                "账号 %s 余额 %s 低于提醒线 %s",
                                row.name,
                                balance,
                                row.balance_alert,
                            )
                await session.commit()

        ok, failed = await TenantSweep.each(fetch, handle)
        if failed:
            logger.warning("检查账号：%d 个成功，%d 个失败", ok, failed)
        await self._check_market(abnormal)

    async def _abnormal(self) -> set[UUID]:
        """网关标了异常的账号和市场模型：先从库里取有哪些，再一次问它们的标记。

        ★ 不在 Redis 里扫键：扫描会看到别的服务的键，运行账号没有这个权限。"""
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sm() as session:
                accounts = await session.scalars(select(GwAccount.uuid).where(GwAccount.enabled))
                market = await session.scalars(
                    select(GwMarketModel.uuid).where(GwMarketModel.status != "disabled")
                )
                known = [*accounts, *market]
        _, issues = await self._health.lookup([], known)
        return set(issues)

    async def _check_market(self, abnormal: set[UUID]) -> None:
        """标了异常的市场模型测一次，好了就解除（MarketService.probe）。停用的不测。"""
        if not abnormal:
            return
        async with self._sm() as session:
            rows = list(
                await session.scalars(
                    select(GwMarketModel).where(
                        GwMarketModel.uuid.in_(abnormal), GwMarketModel.status != "disabled"
                    )
                )
            )
            market = MarketService(session, secrets=self._secrets, accounts=self._service(session))
            # 逐个：各个模型各自的上游，各测一次
            for row in rows:
                try:
                    result = await market.probe(row, self._client)
                except Exception:
                    logger.warning("检查市场模型 %s 失败", row.name, exc_info=True)
                    continue
                if result.ok:
                    logger.info("市场模型 %s 恢复了，解除异常", row.name)
            await session.commit()


class KeyRefresh(Job):
    type = "modelgateway.key_refresh"
    description = "重算用户 Key 的有效模型"

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        perms: Permissions,
        subjects: SubjectsCache,
        secrets: ModelSecrets,
        *,
        redis: Any | None = None,
        lock_ttl_s: int = 240,
    ) -> None:
        self._sm = sessionmaker
        self._perms = perms
        self._subjects = subjects
        self._secrets = secrets
        self._redis = redis
        self._lock_ttl_s = lock_ttl_s

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        if await _try_job_lock(self._redis, self.type, ttl_s=self._lock_ttl_s):
            await self.refresh()

    async def refresh(self) -> None:
        """重算一遍（命令行也能直接调）。"""

        async def fetch() -> list[tuple[UUID, UUID]]:
            async with self._sm() as session:
                tenants = await session.scalars(
                    select(GwApiKey.tenant_uuid).where(GwApiKey.key_type == "user").distinct()
                )
                return [(t, t) for t in tenants]

        async def handle(_: UUID) -> None:
            # 一个企业一批批地算：每批的持有人问用户中心一次，单独一个事务
            after = 0
            while True:
                async with self._sm() as session:
                    keys = (
                        await session.scalars(
                            select(GwApiKey)
                            .where(GwApiKey.key_type == "user", GwApiKey.id > after)
                            .order_by(GwApiKey.id)
                            .limit(_REFRESH_BATCH)
                        )
                    ).all()
                    if not keys:
                        return
                    after = keys[-1].id
                    service = KeyService(
                        session, ModelRegistry(session, self._perms), self._subjects, self._secrets
                    )
                    await service.refresh(keys, fresh=True)
                    await session.commit()
                    await ConfigNotifier.flush(session)

        await TenantSweep.each(fetch, handle)


class CallRetentionJob(Job):
    type = "modelgateway.call_retention"
    description = "删掉保留期之外的调用记录"

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        months: int | Callable[[], int],
        *,
        redis: Any | None = None,
        lock_ttl_s: int = 3600,
    ) -> None:
        """months 给函数时每次跑都取一次（保留期是系统参数，运营中心改了下一次就按新的）。"""
        self._keeper = PartitionKeeper(sessionmaker)
        self._months = months
        self._redis = redis
        self._lock_ttl_s = lock_ttl_s

    async def execute(self, ctx: JobContext, params: Any) -> None:
        if not await _try_job_lock(self._redis, self.type, ttl_s=self._lock_ttl_s):
            return
        months = self._months() if callable(self._months) else self._months
        cutoff = datetime.now(UTC).replace(day=1) - timedelta(days=31 * months)
        dropped = await self._keeper.drop_before(cutoff)
        if dropped:
            logger.info("删掉了保留期之外的调用记录分区：%s", ", ".join(dropped))


class KmsRewrap(Job):
    type = "modelgateway.kms_rewrap"
    description = "KMS 轮换以后，把账号密钥、客户端 Key 原文换成主版本加密的"

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        secrets: ModelSecrets,
        *,
        redis: Any | None = None,
        lock_ttl_s: int = 3600,
    ) -> None:
        self._sm = sessionmaker
        self._rewrap = RewrapJob(secrets.kms)
        self._redis = redis
        self._lock_ttl_s = lock_ttl_s

    async def execute(self, ctx: JobContext | None, params: Any) -> None:
        if not await _try_job_lock(self._redis, self.type, ttl_s=self._lock_ttl_s):
            return

        async def fetch() -> list[tuple[UUID, UUID]]:
            async with self._sm() as session:
                tenants = set(
                    await session.scalars(
                        select(GwAccount.tenant_uuid).where(GwAccount.secret_kms.is_not(None))
                    )
                )
                tenants |= set(
                    await session.scalars(
                        select(GwApiKey.tenant_uuid).where(GwApiKey.secret_kms.is_not(None))
                    )
                )
                return [(t, t) for t in tenants]

        async def handle(tenant: UUID) -> None:
            async with self._sm() as session:
                accounts = {
                    a.uuid: a
                    for a in await session.scalars(
                        select(GwAccount).where(GwAccount.secret_kms.is_not(None))
                    )
                }
                keys = {
                    k.uuid: k
                    for k in await session.scalars(
                        select(GwApiKey).where(GwApiKey.secret_kms.is_not(None))
                    )
                }

                def save_account(uuid: UUID, ciphertext: str) -> None:
                    accounts[uuid].secret_kms = ciphertext

                def save_key(uuid: UUID, ciphertext: str) -> None:
                    keys[uuid].secret_kms = ciphertext

                rows = [(u, a.secret_kms or "") for u, a in accounts.items()]
                changed = await self._rewrap.run(rows, save_account)
                if changed:
                    # 网关的配置快照里是账号密钥的密文：不重新加载就一直用旧版本解
                    ConfigNotifier.mark(session, tenant=tenant, tenant_changed=True)
                await self._rewrap.run([(u, k.secret_kms or "") for u, k in keys.items()], save_key)
                await session.commit()
                await ConfigNotifier.flush(session)

        ok, failed = await TenantSweep.each(fetch, handle)
        if failed:
            logger.warning("KMS 换新：%d 个租户成功，%d 个失败", ok, failed)
