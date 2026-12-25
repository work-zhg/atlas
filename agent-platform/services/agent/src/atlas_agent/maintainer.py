from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import background
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import select

from . import kms
from .browser.component import BrowserComponent
from .credentials.repo import make_client, sweep_pending
from .credentials.sites.service import recheck_hosts
from .db.models import SandboxAccountRow
from .instance import instance_id
from .redisx import shared_redis
from .repositories.thread import ThreadRepository
from .sandbox.component import SandboxComponent

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from .memory import Backfiller
    from .settings import Settings

logger = logging.getLogger(__name__)

__all__ = ["Maintainer"]

LEADER_KEY = "atlas:maintainer"
INSTANCE_PREFIX = "atlas:instance:"
_SANDBOX_IDLE_S = 60.0
_KMS_REWRAP_FIRST_S = 300.0
_REPO_SWEEP_S = 3600.0
_HOST_RECHECK_S = 86400.0

_RENEW = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "  return redis.call('pexpire', KEYS[1], ARGV[2]) "
    "end return 0"
)
_RELEASE = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end return 0"
)


class Maintainer:
    def __init__(
        self,
        settings: Settings,
        sessionmaker: async_sessionmaker[AsyncSession],
        *,
        backfiller: Backfiller | None = None,
        setup_secrets: Callable[[], Awaitable[int]] | None = None,
    ) -> None:
        self._settings = settings
        self._sessionmaker = sessionmaker
        self._backfiller = backfiller
        self._setup_secrets = setup_secrets
        self._backfill_task: asyncio.Task[int] | None = None
        self._me = instance_id()
        self._lease_ms = int(settings.maintainer_lease_s * 1000)
        self._leader = False
        self._due: dict[str, float] = {}

    async def run_forever(self) -> None:
        tick = max(self._settings.maintainer_lease_s / 3, 0.5)
        while True:
            redis = shared_redis()
            try:
                await redis.set(INSTANCE_PREFIX + self._me, "1", px=self._lease_ms)
                await self._elect(redis)
                if self._leader:
                    with background("maintainer"):
                        await self._run_due(redis)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("维护者这一轮失败", exc_info=True)
            await asyncio.sleep(tick)

    async def release(self) -> None:
        redis = shared_redis()
        try:
            await redis.eval(_RELEASE, 1, LEADER_KEY, self._me)
            await redis.delete(INSTANCE_PREFIX + self._me)
        except Exception:
            logger.warning("维护者让位失败", exc_info=True)

    async def _elect(self, redis: Any) -> None:
        held = bool(await redis.eval(_RENEW, 1, LEADER_KEY, self._me, str(self._lease_ms)))
        if not held:
            held = bool(await redis.set(LEADER_KEY, self._me, nx=True, px=self._lease_ms))
        if held and not self._leader:
            logger.info("本实例成为维护者（%s）", self._me)
            now = time.monotonic()
            self._due = {
                "pods": now + self._settings.pod_reap_interval_s,
                "sandbox_idle": now + _SANDBOX_IDLE_S,
                "memory_backfill": now + self._settings.memory_backfill_scan_s,
                "kms_rewrap": now + _KMS_REWRAP_FIRST_S,
                "repo_sweep": now + _KMS_REWRAP_FIRST_S,
                "host_recheck": now + _KMS_REWRAP_FIRST_S,
            }
        elif not held and self._leader:
            logger.info("本实例不再是维护者")
        self._leader = held

    async def _run_due(self, redis: Any) -> None:
        now = time.monotonic()
        if now >= self._due.get("pods", now + 1):
            self._due["pods"] = now + self._settings.pod_reap_interval_s
            await self._reap_pods(redis)
        if now >= self._due.get("sandbox_idle", now + 1):
            self._due["sandbox_idle"] = now + _SANDBOX_IDLE_S
            await self._reap_idle(redis)
        rewrap_every = self._settings.kms_rewrap_interval_s
        if rewrap_every > 0 and now >= self._due.get("kms_rewrap", now + 1):
            self._due["kms_rewrap"] = now + rewrap_every
            try:
                n = await kms.rewrap_sandbox_tokens(kms.get_kms(), self._sessionmaker)
                if n:
                    logger.info("沙箱令牌换新：%d 条", n)
            except Exception:
                logger.warning("沙箱令牌换新失败", exc_info=True)
            try:
                n = await kms.rewrap_credentials(kms.get_kms(), self._sessionmaker)
                if n:
                    logger.info("凭据原文换新：%d 条", n)
            except Exception:
                logger.warning("凭据原文换新失败", exc_info=True)
            if self._setup_secrets is not None:
                try:
                    n = await self._setup_secrets()
                    if n:
                        logger.info("新租户初始化的上游密钥换新：%d 个", n)
                except Exception:
                    logger.warning("新租户初始化的上游密钥换新失败", exc_info=True)
        if self._settings.coderepo_url and now >= self._due.get("repo_sweep", now + 1):
            self._due["repo_sweep"] = now + _REPO_SWEEP_S
            try:
                done, left = await sweep_pending(self._settings, self._sessionmaker)
                if done or left:
                    logger.info("代码仓库补删公钥：删掉 %d 把，还剩 %d 把", done, left)
            except Exception:
                logger.warning("代码仓库补删公钥失败", exc_info=True)
        if now >= self._due.get("host_recheck", now + 1):
            self._due["host_recheck"] = now + _HOST_RECHECK_S
            try:
                checked, changed = await recheck_hosts(
                    self._sessionmaker, make_client(self._settings)
                )
                if changed:
                    logger.warning("复查 SSH 主机：%d 台里 %d 台身份变了", checked, changed)
            except Exception:
                logger.warning("复查 SSH 主机失败", exc_info=True)
        if self._backfiller is not None and now >= self._due.get("memory_backfill", now + 1):
            self._due["memory_backfill"] = now + self._settings.memory_backfill_scan_s
            if self._backfill_task is None or self._backfill_task.done():
                self._backfill_task = asyncio.create_task(
                    self._backfiller.run_due(), name="memory-backfill"
                )

    async def stop(self) -> None:
        task = self._backfill_task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _sandbox_tenants(self) -> list[UUID]:
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessionmaker() as session:
                stmt = select(SandboxAccountRow.tenant_uuid).distinct()
                return list((await session.execute(stmt)).scalars())

    async def _reap_idle(self, redis: Any) -> None:
        sandbox = SandboxComponent.build(self._settings, redis, sessions=self._sessionmaker)
        BrowserComponent.attach(self._settings, sandbox, sessions=self._sessionmaker)
        # 逐个：每个租户进入自己的上下文；一家失败不挡别家
        for tenant in await self._sandbox_tenants():
            with TenantScope.enter(tenant):
                try:
                    await sandbox.pods.reaper.reap()
                except Exception:
                    logger.warning("会话 Pod 闲置回收失败 租户=%s", tenant, exc_info=True)
                if self._settings.sandbox_enabled:
                    try:
                        await sandbox.native.reaper.reap()
                    except Exception:
                        logger.warning("原生沙箱闲置回收失败 租户=%s", tenant, exc_info=True)

    async def _reap_pods(self, redis: Any) -> None:
        sandbox = SandboxComponent.build(self._settings, redis, sessions=self._sessionmaker)
        browser = BrowserComponent.attach(self._settings, sandbox, sessions=self._sessionmaker)
        # 逐个：每个租户进入自己的上下文，只看自己的数据
        for tenant in await self._sandbox_tenants():
            with TenantScope.enter(tenant):
                async with self._sessionmaker() as session:
                    live = list(await ThreadRepository(session).live_ids())
                steps: list[tuple[str, Any]] = [
                    ("会话 Pod 孤儿回收", lambda live=live: sandbox.pods.reap_orphans(live))
                ]
                if self._settings.sandbox_enabled:
                    steps.append(
                        ("原生沙箱孤儿回收", lambda live=live: sandbox.native.reap_orphans(live))
                    )
                steps.append(("通用供给对账", sandbox.provisioning.reconcile))
                if browser is not None:
                    steps.append(
                        ("浏览器宿主对账", lambda: browser.registry.prune(sandbox.provisioning))
                    )
                # 逐个：固定几个清理步骤，前一步失败不挡后一步
                for name, step in steps:
                    try:
                        await step()
                    except Exception:
                        logger.warning("%s失败 租户=%s", name, tenant, exc_info=True)
        cutoff = datetime.now(UTC) - timedelta(days=self._settings.sandbox_event_retention_days)
        with TenantScope.system(SystemReason.SWEEP):
            for name, step in (
                ("沙箱基座对账", sandbox.runtime.reconcile),
                ("清理沙箱生命周期日志", lambda: sandbox.runtime.purge_history(cutoff)),
            ):
                try:
                    await step()
                except Exception:
                    logger.warning("%s失败", name, exc_info=True)
