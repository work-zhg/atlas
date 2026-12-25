from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Iterable
from typing import Any, TypeVar
from uuid import UUID

from .context import SystemReason, TenantScope, TenantViolation

__all__ = ["TenantNaming", "TenantSweep", "tenant_headers"]

logger = logging.getLogger(__name__)

T = TypeVar("T")

TENANT_HEADER = "X-Tenant-Id"


def tenant_headers(tenant_uuid: UUID | None = None) -> dict[str, str]:
    tenant = tenant_uuid or TenantScope.current()
    if tenant is None:
        raise TenantViolation(
            TenantViolation.MISSING, "调用下游服务时没有租户上下文，也没有给出目标租户"
        )
    return {TENANT_HEADER: str(tenant)}


class TenantSweep:
    @staticmethod
    async def each(
        fetch: Callable[[], Awaitable[Iterable[tuple[T, UUID]]]],
        handle: Callable[[T], Awaitable[Any]],
    ) -> tuple[int, int]:
        with TenantScope.system(SystemReason.SWEEP):
            items = list(await fetch())
        ok = failed = 0
        # 逐个：每条进入各自的租户上下文，一条失败不挡后面的
        for item, tenant in items:
            try:
                with TenantScope.enter(tenant):
                    await handle(item)
                ok += 1
            except Exception:
                failed += 1
                logger.exception("巡检处理一条失败：租户 %s · %r", tenant, item)
        return ok, failed


class TenantNaming:
    LABEL = "atlas.tenant"

    @staticmethod
    def object_prefix(*parts: str) -> str:
        tenant = TenantScope.require()
        clean = [p.strip("/") for p in parts if p and p.strip("/")]
        return "/".join([str(tenant), *clean])

    @staticmethod
    def qualified(name: str) -> str:
        return f"{TenantScope.require()}:{name}"

    @staticmethod
    def labels() -> dict[str, str]:
        return {TenantNaming.LABEL: str(TenantScope.require())}
