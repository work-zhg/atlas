"""维护者：全局只需要一个实例做的周期任务（横向扩展设计 §7.1）。

每个执行器都参与竞选（Redis SET NX PX + 续租），持有者定期执行，进程退出后别的实例接任：

    孤儿沙箱回收     每 pod_reap_interval_s：会话已不存在或已归档的会话 Pod 与原生沙箱（只释放业务，
                     沙箱退不退役由通用供给按绑定决定）；随后两层对账：通用供给重试卡在退役的、
                     删基座里没有登记的实例；基座删 OpenSandbox 上没有登记的（存量沙箱也在其中），
                     并按保留期清理生命周期日志
    沙箱闲置回收     每分钟：原生沙箱没有命令在跑且闲置超过 sandbox_idle_ttl_s；会话 Pod 没有没结束
                     的 run 且最近一次结束超过 cli_pod_idle_ttl_s
    会话后补记       每 memory_backfill_scan_s：空闲 / 归档的会话补上漏记的记忆、拆小超限的主题
                     （doc/memory-design.html §4.5）。★ 另起任务跑：一批要调几次 LLM，不能挡住
                     上面几项；上一批没跑完就不起下一批
    沙箱令牌换新     每 kms_rewrap_interval_s：KMS 轮换后把旧版本加密的令牌、凭据原文换成主版本的
                     （kms.py）
    代码仓库补删     每小时：密钥删了、换了时没能从代码仓库账号上删掉的公钥（coderepo 当时连不上），
                     再删一次（credentials/repo）
    主机复查         每天：凭据记住的 SSH 主机再取一次主机公钥，不一样就标「身份变了」、
                     暂停它的 SSH，等用户确认（credentials/sites）

另外每个实例都写心跳（atlas:instance:{id}）—— 「所属实例还在不在」靠它判断。

★ run 的兜底（满了没接的、交接的、租约过期的、续跑信号丢了的）**不在这里**：它是执行器的
  兜底任务，每个实例都跑、逐个抢锁（executor/scheduling.py 的 RecoveryJob），不需要选主。
"""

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
#: 成为维护者后多久做第一次令牌换新（之后按 kms_rewrap_interval_s）
_KMS_REWRAP_FIRST_S = 300.0
#: 代码仓库上待删除的公钥多久补删一次
_REPO_SWEEP_S = 3600.0
#: 凭据记住的 SSH 主机多久复查一次
_HOST_RECHECK_S = 86400.0

#: 只续自己持有的（GET 与 PEXPIRE 之间不能有窗口）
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
        #: 会话后补记。None = 没接入记忆服务
        self._backfiller = backfiller
        #: 新租户初始化里 MCP 服务的上游密钥换新（ops/setup.py SetupStore.rewrap_secrets）
        self._setup_secrets = setup_secrets
        self._backfill_task: asyncio.Task[int] | None = None
        self._me = instance_id()
        self._lease_ms = int(settings.maintainer_lease_s * 1000)
        self._leader = False
        #: 任务名 → 下次到期的 monotonic 时刻。成为维护者时才排上
        self._due: dict[str, float] = {}

    async def run_forever(self) -> None:
        tick = max(self._settings.maintainer_lease_s / 3, 0.5)
        while True:
            # 共享的短命令客户端（redisx.RedisComponent），不关
            redis = shared_redis()
            try:
                await redis.set(INSTANCE_PREFIX + self._me, "1", px=self._lease_ms)
                await self._elect(redis)
                if self._leader:
                    with background("maintainer"):  # 每一轮一个编号
                        await self._run_due(redis)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("维护者这一轮失败", exc_info=True)
            await asyncio.sleep(tick)

    async def release(self) -> None:
        """停机时让位，别的实例下一个节拍就能接任（而不是等租约过期）。"""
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
            # ★ Pod 回收不在接任的那一刻做：刚起来的集群里会话正在建 Pod，等一个周期再说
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
        """停机：取消正在跑的补记（进度只在一个会话处理完后推进，取消不会丢东西）。"""
        task = self._backfill_task
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

    async def _sandbox_tenants(self) -> list[UUID]:
        """有沙箱账户的租户。沙箱巡检按租户逐个做（跨租户巡检的固定写法，atlas_tenancy）：
        每个租户里照常自动过滤，回收时写的行自动归这个租户。"""
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessionmaker() as session:
                stmt = select(SandboxAccountRow.tenant_uuid).distinct()
                return list((await session.execute(stmt)).scalars())

    async def _reap_idle(self, redis: Any) -> None:
        sandbox = SandboxComponent.build(self._settings, redis, sessions=self._sessionmaker)
        # 浏览器的附加件：退役前导出登录态（闲置回收是最常见的退役）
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
        """会话已不存在（或已归档）的会话 Pod 与原生沙箱：释放它们的业务，再两层对账。

        ★ 名单是**取完马上用**的：先登记再建，取名单与回收之间新建的会话，它的业务早已登记，
          孤儿回收只看业务在不在名单上，不会误删。
        ★ 归档的会话不算活（ThreadRepository.live_ids）：task 的 fresh=true 每丢一次子会话，
          就会留下一个再也用不上的会话 Pod。
        """
        sandbox = SandboxComponent.build(self._settings, redis, sessions=self._sessionmaker)
        browser = BrowserComponent.attach(self._settings, sandbox, sessions=self._sessionmaker)
        # ① 按租户：孤儿回收、通用供给对账、浏览器宿主对账 —— 都只看这个租户自己的数据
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
                    # 沙箱没走退役（被驱逐、对账删掉）时留下的宿主登记
                    steps.append(
                        ("浏览器宿主对账", lambda: browser.registry.prune(sandbox.provisioning))
                    )
                # 逐个：固定几个清理步骤，前一步失败不挡后一步
                for name, step in steps:
                    try:
                        await step()
                    except Exception:
                        logger.warning("%s失败 租户=%s", name, tenant, exc_info=True)
        # ② 系统范围：基座对账拿集群里实际的沙箱和全部登记比，按租户做会把别的租户的沙箱
        #    当成没登记的删掉；清理生命周期日志按时间跨租户删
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
