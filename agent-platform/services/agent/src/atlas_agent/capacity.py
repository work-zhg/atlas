from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import TenantCapacityRow
from .i18n import t
from .repositories.capacity import CapacityRepository, UsageMeter

if TYPE_CHECKING:
    from .params import RuntimeConfig

__all__ = ["Admission", "CapacityService", "Limits", "Quota", "ResourceKind", "TenantUsage", "Used"]

Measure = Callable[[], Awaitable[int]]


class ResourceKind(StrEnum):
    RUN = "run"
    SANDBOX = "sandbox"
    STORAGE = "storage"


_WHAT = {
    ResourceKind.RUN: t("capacity.runs"),
    ResourceKind.SANDBOX: t("capacity.sandboxes"),
    ResourceKind.STORAGE: t("capacity.storage"),
}


@dataclass(frozen=True)
class Quota:
    running_runs: int | None = None
    sandboxes: int | None = None
    storage_bytes: int | None = None

    def limit(self, kind: ResourceKind) -> int | None:
        return {
            ResourceKind.RUN: self.running_runs,
            ResourceKind.SANDBOX: self.sandboxes,
            ResourceKind.STORAGE: self.storage_bytes,
        }[kind]


@dataclass(frozen=True)
class Limits:
    defaults: Quota
    runs_per_person: int | None = None


@dataclass(frozen=True)
class Admission:
    allowed: bool
    kind: ResourceKind
    layer: str | None = None
    limit: int | None = None
    used: int = 0

    @property
    def message(self) -> str:
        if self.allowed:
            return ""
        who = t("capacity.organization") if self.layer == "tenant" else t("capacity.you")
        return t("capacity.full", who=who, what=_WHAT[self.kind], limit=self.limit, used=self.used)


@dataclass(frozen=True)
class Used:
    running_runs: int = 0
    sandboxes: int = 0
    storage_bytes: int = 0


@dataclass(frozen=True)
class TenantUsage:
    tenant_uuid: UUID
    quota: Quota
    is_default: bool
    used: Used


def _none_if_zero(value: int) -> int | None:
    return value if value > 0 else None


class TenantCapacity:
    def __init__(self, row: TenantCapacityRow | None, defaults: Quota) -> None:
        self.is_default = row is None or row.is_default
        self.quota = (
            defaults
            if row is None or row.is_default
            else Quota(row.running_runs, row.sandboxes, row.storage_bytes)
        )

    def admit(
        self,
        kind: ResourceKind,
        tenant_used: int,
        *,
        adding: int = 1,
        person_used: int = 0,
        person_limit: int | None = None,
    ) -> Admission:
        limit = self.quota.limit(kind)
        if limit is not None and tenant_used + adding > limit:
            return Admission(False, kind, "tenant", limit, tenant_used)
        if person_limit is not None and person_used + adding > person_limit:
            return Admission(False, kind, "person", person_limit, person_used)
        return Admission(True, kind)

    @staticmethod
    def change(row: TenantCapacityRow, quota: Quota | None, by: str) -> None:
        row.is_default = quota is None
        own = quota or Quota()
        row.running_runs, row.sandboxes = own.running_runs, own.sandboxes
        row.storage_bytes = own.storage_bytes
        row.updated_by = by[:64]
        row.version += 1


class CapacityService:
    def __init__(self, config: RuntimeConfig) -> None:
        self._config = config

    async def _defaults(self) -> Quota:
        runs, sandboxes, storage = await self._config.capacity_defaults()
        return Quota(_none_if_zero(runs), _none_if_zero(sandboxes), _none_if_zero(storage))

    async def limits(self) -> Limits:
        defaults = await self._defaults()
        per_runs, _, _ = await self._config.per_person()
        return Limits(defaults, _none_if_zero(per_runs))

    async def admit_run(self, session: AsyncSession, run_uuid: UUID, limits: Limits) -> Admission:
        repo, meter = CapacityRepository(session), UsageMeter(session)
        capacity = TenantCapacity(await repo.lock(), limits.defaults)
        user = await meter.run_owner(run_uuid)
        tenant_used = await meter.running_runs(exclude=run_uuid)
        person_used = 0
        if limits.runs_per_person and user is not None:
            person_used = await meter.running_runs(user=user, exclude=run_uuid)
        return capacity.admit(
            ResourceKind.RUN,
            tenant_used,
            person_used=person_used,
            person_limit=limits.runs_per_person,
        )

    async def admit_sandbox(
        self, session: AsyncSession, user_uuid: UUID, limits: Limits
    ) -> Admission:
        repo, meter = CapacityRepository(session), UsageMeter(session)
        capacity = TenantCapacity(await repo.lock(), limits.defaults)
        if capacity.quota.sandboxes is None:
            return Admission(True, ResourceKind.SANDBOX)
        return capacity.admit(ResourceKind.SANDBOX, await meter.sandboxes())

    async def admit_storage(
        self,
        session: AsyncSession,
        user_uuid: UUID,
        *,
        measure: Measure,
        adding: int,
        limits: Limits,
    ) -> Admission:
        repo, meter = CapacityRepository(session), UsageMeter(session)
        capacity = TenantCapacity(await repo.get(), limits.defaults)
        if capacity.quota.storage_bytes is None:
            return Admission(True, ResourceKind.STORAGE)
        await repo.record_storage(user_uuid, await measure())
        return capacity.admit(ResourceKind.STORAGE, await meter.storage_bytes(), adding=adding)

    async def record_storage(self, session: AsyncSession, user_uuid: UUID, used: int) -> None:
        await CapacityRepository(session).record_storage(user_uuid, used)

    async def quota(
        self, session: AsyncSession, defaults: Quota | None = None
    ) -> tuple[Quota, bool]:
        if defaults is None:
            defaults = await self._defaults()
        capacity = TenantCapacity(await CapacityRepository(session).get(), defaults)
        return capacity.quota, capacity.is_default

    async def set_quota(self, session: AsyncSession, quota: Quota | None, *, by: str) -> None:
        row = await CapacityRepository(session).lock()
        TenantCapacity.change(row, quota, by)

    async def usage(self, session: AsyncSession) -> TenantUsage:
        quota, is_default = await self.quota(session)
        tenant = TenantScope.require()
        used = await self.used_of(session, [tenant])
        return TenantUsage(tenant, quota, is_default, used[tenant])

    @staticmethod
    async def used_of(session: AsyncSession, tenants: Sequence[UUID]) -> dict[UUID, Used]:
        found = await UsageMeter(session).used_of(tenants)
        return {t: Used(*numbers) for t, numbers in found.items()}

    @staticmethod
    async def used_in_all(session: AsyncSession) -> Used:
        meter = UsageMeter(session)
        return Used(
            await meter.running_runs(), await meter.sandboxes(), await meter.storage_bytes()
        )

    @staticmethod
    async def customized(
        session: AsyncSession, *, limit: int, offset: int
    ) -> tuple[list[TenantCapacityRow], int]:
        return await CapacityRepository(session).customized(limit=limit, offset=offset)


def describe(admission: Admission) -> dict[str, Any]:
    return {
        "allowed": admission.allowed,
        "kind": admission.kind.value,
        "layer": admission.layer,
        "limit": admission.limit,
        "used": admission.used,
        "message": admission.message,
    }
