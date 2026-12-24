"""沙箱组件的装配：按配置把基座、通用供给和三个业务领域装在一起（组合根用）。

    lifecycle_servers   lifecycle server 实例：sbx、cli，部署了评测档时还有 bench
                        （名字 = 模板绑定的 server）
    SandboxComponent    一组装好的对象：runtime、exec、channels、egress、provisioning、native、
                        pods、ledger

★ 构造不做 IO：哪里有 Redis 客户端就在哪里装一份（一段 run、一次维护、一个请求）。进程内的缓存
  （供给的 by_biz、execd 的地址）跟着各自的生命周期走。
★ 通用供给在这里登记两种业务类型（NATIVE、CLI_AGENT）：供给不认识它们，业务领域的服务也不直接调
  自己的种类。
★ 每人配额、镜像白名单读运行期配置（runtime_config.py），每次分配 / 准入时查库，改了不用重启。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

import httpx
from atlas_redis import KeySpace, RedisClient, SharedSlots

from ..capacity import CapacityService
from ..db.session import get_sessionmaker
from ..runtime_config import RuntimeConfig
from .base.execution.channels import SandboxChannels
from .base.execution.execd import ExecdChannel
from .base.execution.ledger import ActivityLedger
from .base.lifecycle.runtime import OpenSandboxRuntime
from .base.lifecycle.server import LifecycleServer
from .base.network.egress import OpenSandboxEgress
from .exec import ExecutionLedger
from .native import ImagePolicy, NativeSandboxKind, NativeSandboxService
from .provisioning.model import QuotaPolicy
from .provisioning.service import ColdStarts, SandboxProvisioning, TenantQuotaCheck
from .session_pod import BridgeLauncher, CliPodKind, SessionPods

if TYPE_CHECKING:
    from datetime import datetime

    from atlas_redis import RedisClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from ..config import Settings

__all__ = ["SandboxComponent", "lifecycle_servers"]


def lifecycle_servers(
    settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, LifecycleServer]:
    pairs = {
        "sbx": (settings.opensandbox_sbx_url, settings.opensandbox_sbx_api_key),
        "cli": (settings.opensandbox_cli_url, settings.opensandbox_cli_api_key),
    }
    if settings.opensandbox_bench_url:
        pairs["bench"] = (settings.opensandbox_bench_url, settings.opensandbox_bench_api_key)
    return {
        name: LifecycleServer(
            name, str(url), key, timeout_s=settings.opensandbox_timeout_s, transport=transport
        )
        for name, (url, key) in pairs.items()
    }


@dataclass
class SandboxComponent:
    runtime: OpenSandboxRuntime
    exec: ExecdChannel
    channels: SandboxChannels
    egress: OpenSandboxEgress
    provisioning: SandboxProvisioning
    native: NativeSandboxService
    pods: SessionPods
    ledger: ExecutionLedger

    @classmethod
    def build(
        cls,
        settings: Settings,
        redis: RedisClient,
        *,
        sessions: async_sessionmaker[AsyncSession] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        files_transport: httpx.BaseTransport | None = None,
    ) -> SandboxComponent:
        sessions = sessions or get_sessionmaker()
        client = redis if isinstance(redis, RedisClient) else RedisClient(redis, service="agent")
        runtime = OpenSandboxRuntime(
            lifecycle_servers(settings, transport=transport),
            sessions,
            redis,
            launch_wait_s=settings.opensandbox_timeout_s,
            settle_timeout_s=settings.opensandbox_timeout_s,
        )
        activity = ActivityLedger(redis)
        exec = ExecdChannel(
            runtime,
            activity,
            usage_scope=settings.sandbox_usage_scope,
            transport=transport,
            files_transport=files_transport,
        )
        egress = OpenSandboxEgress(
            runtime, ready_timeout_s=settings.cli_ready_timeout_s, transport=transport
        )
        # 配额和镜像白名单是运行期配置：每次分配 / 准入时现取，默认值是同名的部署配置
        config = RuntimeConfig(settings, sessions)

        async def quota() -> QuotaPolicy:
            return QuotaPolicy(await config.sandbox_quota(), settings.sandbox_quota_per_agent)

        capacity = CapacityService(config)

        async def tenant_quota() -> TenantQuotaCheck:
            # 份额配置在打开供给事务之前读，事务里只锁行、数数（capacity.py）
            limits = await capacity.limits()

            async def check(session: AsyncSession, user: UUID) -> str | None:
                admission = await capacity.admit_sandbox(session, user, limits)
                return None if admission.allowed else admission.message

            return check

        provisioning = SandboxProvisioning(
            runtime,
            sessions,
            quota=quota,
            cache_s=settings.sandbox_binding_cache_s,
            tenant_quota=tenant_quota,
            cold_starts=ColdStarts(
                SharedSlots(client, KeySpace("agent", "sandbox")),
                settings.sandbox_create_concurrency,
            ),
        )
        images = ImagePolicy(
            settings.sandbox_default_image,
            config.image_allow_prefixes,
            bench_available=bool(settings.opensandbox_bench_url),
        )
        provisioning.register(NativeSandboxKind(settings, exec, images))
        provisioning.register(CliPodKind(settings, egress, exec))

        async def open_runs(
            thread_uuids: Sequence[UUID],
        ) -> dict[UUID, tuple[bool, datetime | None]]:
            from ..repositories.run import RunRepository

            async with sessions() as session:
                return await RunRepository(session).activity_of(thread_uuids)

        return cls(
            runtime=runtime,
            exec=exec,
            channels=SandboxChannels(runtime, activity),
            egress=egress,
            provisioning=provisioning,
            native=NativeSandboxService(
                provisioning, exec, idle_ttl_s=lambda: settings.sandbox_idle_ttl_s
            ),
            pods=SessionPods(
                provisioning,
                BridgeLauncher(settings, runtime, exec, transport=transport),
                settings,
                runs=open_runs,
            ),
            ledger=ExecutionLedger(sessions, redis),
        )
