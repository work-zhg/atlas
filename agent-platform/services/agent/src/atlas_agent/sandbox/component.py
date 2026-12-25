from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

import httpx
from atlas_redis import KeySpace, RedisClient, SharedSlots

from ..capacity import CapacityService
from ..db.session import get_sessionmaker
from ..params import RuntimeConfig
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

    from ..settings import Settings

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
        config = RuntimeConfig(settings, sessions)

        async def quota() -> QuotaPolicy:
            return QuotaPolicy(await config.sandbox_quota(), settings.sandbox_quota_per_agent)

        capacity = CapacityService(config)

        async def tenant_quota() -> TenantQuotaCheck:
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
