"""容量（c4-model/agent/code-capacity.html）：租户份额和每人上限的准入。

共用设施分三层：总容量（部署的执行能力：执行器每实例的槽位、集群资源，不在这里）、租户份额
（运营中心经运营接口定，tenant_capacity）、每人上限（租户设置，应用配置库）。本组件管后两层。

    admit_run       Run 执行器认领 run 的事务里：锁住租户的份额行，数持有租约的 run
    admit_sandbox   沙箱供给登记新沙箱的事务里：同样先锁行，数在建 / 就绪的沙箱
    admit_storage   上传前：租户的用量是各人最近一次现算的用量之和（软上限）

★ 先锁行再数，同一个租户的认领串行，不会超（先数再建在并发时只是软上限）。不用 Redis 计数：
  计数会和真实状态漂移，进程崩了还要回收。
★ 用量从各自的数据里数：在跑的 run = 持有有效租约的 run（挂起、排队、租约过期等接管的都不算 ——
  否则份额满时连接管孤儿 run 都会被它自己挡住；CLI 等人两分钟没动静也挂起，本机 CLI 除外）；
  沙箱 = 没退役的。存储例外（按目录统计太慢）。
★ 0 / 空 = 不限。默认份额和每人上限的系统值都是 0：没配就和多租户之前一样。
★ 准入要用的配置（默认份额、每人上限）由调用方在**打开准入事务之前**读好（limits），事务里只锁行、
  数数。读配置要另借一个连接：持有事务的连接时再借，同时准入的一多，整个连接池会被「拿着一个、
  等第二个」的准入占满，一起等到超时（2026-11-26 日本服务器并发压测，24 个同时开跑就卡死 30 秒）。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import TenantCapacityRow
from .repositories.capacity import CapacityRepository, UsageMeter

if TYPE_CHECKING:
    from .runtime_config import RuntimeConfig

__all__ = ["Admission", "CapacityService", "Limits", "Quota", "ResourceKind", "TenantUsage", "Used"]

#: 现算一个人的存储用量（字节）
Measure = Callable[[], Awaitable[int]]


class ResourceKind(StrEnum):
    RUN = "run"
    SANDBOX = "sandbox"
    STORAGE = "storage"


_WHAT = {
    ResourceKind.RUN: "同时运行的任务",
    ResourceKind.SANDBOX: "沙箱和会话 Pod",
    ResourceKind.STORAGE: "工作空间存储",
}


@dataclass(frozen=True)
class Quota:
    """一个租户的份额。None = 不限。"""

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
    """准入要用的配置：没单独定份额的租户用的默认份额、每人同时运行的 run。

    CapacityService.limits() 在打开准入事务之前读（见模块说明），再交给 admit_*。
    """

    defaults: Quota
    runs_per_person: int | None = None


@dataclass(frozen=True)
class Admission:
    """一次准入的结论。不行时说清哪一层满了，调用方原样给用户看。"""

    allowed: bool
    kind: ResourceKind
    layer: str | None = None  # "tenant" | "person"
    limit: int | None = None
    used: int = 0

    @property
    def message(self) -> str:
        if self.allowed:
            return ""
        who = "本租户" if self.layer == "tenant" else "你"
        return f"{who}的{_WHAT[self.kind]}已满（上限 {self.limit}，已用 {self.used}）"


@dataclass(frozen=True)
class Used:
    """用量（只有数字）。"""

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
    """一个租户的份额，和按它判的准入。没有行、或标着默认的，用默认份额。"""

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
        """两层都看；每人上限高于租户份额时按份额算：租户这一层先判。"""
        limit = self.quota.limit(kind)
        if limit is not None and tenant_used + adding > limit:
            return Admission(False, kind, "tenant", limit, tenant_used)
        if person_limit is not None and person_used + adding > person_limit:
            return Admission(False, kind, "person", person_limit, person_used)
        return Admission(True, kind)

    @staticmethod
    def change(row: TenantCapacityRow, quota: Quota | None, by: str) -> None:
        """改份额；None = 回到默认份额。"""
        row.is_default = quota is None
        own = quota or Quota()
        row.running_runs, row.sandboxes = own.running_runs, own.sandboxes
        row.storage_bytes = own.storage_bytes
        row.updated_by = by[:64]
        row.version += 1


class CapacityService:
    def __init__(self, config: RuntimeConfig) -> None:
        self._config = config

    # ------------------------------------------------------------------ 份额

    async def _defaults(self) -> Quota:
        runs, sandboxes, storage = await self._config.capacity_defaults()
        return Quota(_none_if_zero(runs), _none_if_zero(sandboxes), _none_if_zero(storage))

    async def limits(self) -> Limits:
        """准入要用的配置。★ 不要在准入事务里调：先调它，再开事务（见模块说明）。"""
        defaults = await self._defaults()
        per_runs, _, _ = await self._config.per_person()
        return Limits(defaults, _none_if_zero(per_runs))

    # ------------------------------------------------------------------ 准入

    async def admit_run(self, session: AsyncSession, run_uuid: UUID, limits: Limits) -> Admission:
        """认领 run 的事务里调：这个租户、这个人还能不能再跑一个。limits 在开事务之前读好。"""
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
        """登记新沙箱的事务里调（复用已有的沙箱不用问）。每人上限仍由供给的 QuotaPolicy 判。"""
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
        """上传前判租户这一层（每人上限由工作空间自己判，它手里有现算的用量）。

        measure 现算这个人的用量（按目录统计，慢）：租户份额不限时不调。算出来的顺手记下，
        租户的用量是各人最近一次的用量之和 —— 软上限。
        """
        repo, meter = CapacityRepository(session), UsageMeter(session)
        capacity = TenantCapacity(await repo.get(), limits.defaults)
        if capacity.quota.storage_bytes is None:
            return Admission(True, ResourceKind.STORAGE)
        await repo.record_storage(user_uuid, await measure())
        return capacity.admit(ResourceKind.STORAGE, await meter.storage_bytes(), adding=adding)

    async def record_storage(self, session: AsyncSession, user_uuid: UUID, used: int) -> None:
        await CapacityRepository(session).record_storage(user_uuid, used)

    # ---------------------------------------------------- 份额的读写（运营接口、租户设置）

    async def quota(
        self, session: AsyncSession, defaults: Quota | None = None
    ) -> tuple[Quota, bool]:
        """当前租户的份额，以及是不是默认份额。defaults 没给就现读（先读配置，再查份额行）。"""
        if defaults is None:
            defaults = await self._defaults()
        capacity = TenantCapacity(await CapacityRepository(session).get(), defaults)
        return capacity.quota, capacity.is_default

    async def set_quota(self, session: AsyncSession, quota: Quota | None, *, by: str) -> None:
        """改当前租户的份额；None = 回到默认份额。运营接口在这个租户的上下文里调。"""
        row = await CapacityRepository(session).lock()
        TenantCapacity.change(row, quota, by)

    async def usage(self, session: AsyncSession) -> TenantUsage:
        """当前租户的份额和用量（只有数字）。"""
        quota, is_default = await self.quota(session)
        tenant = TenantScope.require()
        used = await self.used_of(session, [tenant])
        return TenantUsage(tenant, quota, is_default, used[tenant])

    @staticmethod
    async def used_of(session: AsyncSession, tenants: Sequence[UUID]) -> dict[UUID, Used]:
        """几个租户的用量，三样各一条语句。跨租户时调用方在系统范围里。"""
        found = await UsageMeter(session).used_of(tenants)
        return {t: Used(*numbers) for t, numbers in found.items()}

    @staticmethod
    async def used_in_all(session: AsyncSession) -> Used:
        """全平台的用量；调用方在系统范围里。"""
        meter = UsageMeter(session)
        return Used(
            await meter.running_runs(), await meter.sandboxes(), await meter.storage_bytes()
        )

    @staticmethod
    async def customized(
        session: AsyncSession, *, limit: int, offset: int
    ) -> tuple[list[TenantCapacityRow], int]:
        """单独定过份额的租户 → (这一页, 总数)；调用方在系统范围里。"""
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
