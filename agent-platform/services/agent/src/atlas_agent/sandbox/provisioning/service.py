from __future__ import annotations

import contextlib
import logging
import math
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from typing import TYPE_CHECKING, Any, Protocol, TypeVar
from uuid import UUID

from atlas_base import said
from atlas_redis import SharedSlots

from ...repositories.sandbox_account import AccountConflict, SandboxAccountRepository
from ..base.lifecycle.runtime import DestroyReason, SandboxRuntime
from ..base.lifecycle.server import LifecycleError
from ..base.lifecycle.spec import CreateSpec
from .model import (
    AllocationPolicy,
    BizRef,
    BizType,
    QuotaExceeded,
    QuotaPolicy,
    SandboxAccount,
    SandboxRef,
    SandboxStatus,
    Sharing,
    UserSandbox,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = [
    "SandboxAddon",
    "SandboxKind",
    "SandboxProvisioning",
    "SandboxUnavailableError",
    "TenantQuotaCheck",
    "TenantSandboxQuota",
]

logger = logging.getLogger(__name__)
T = TypeVar("T")

_MAX_ATTEMPTS = 8


TenantQuotaCheck = Callable[["AsyncSession", UUID], Awaitable[str | None]]
TenantSandboxQuota = Callable[[], Awaitable[TenantQuotaCheck]]


class SandboxUnavailableError(RuntimeError):
    pass


class SandboxKind(Protocol):
    biz_type: BizType

    async def admit(self, req: Any) -> None: ...

    def build(self, req: Any, biz: BizRef) -> CreateSpec: ...

    def share(self, req: Any) -> Sharing | None: ...

    async def attach(self, ref: SandboxRef, req: Any, *, created: bool) -> None: ...

    async def ready(self, ref: SandboxRef) -> None: ...


class SandboxAddon(Protocol):
    def applies(self, req: Any) -> bool: ...

    async def on_created(
        self, ref: SandboxRef, req: Any, *, biz_type: BizType, user: UUID
    ) -> None: ...

    async def before_retire(self, ref: SandboxRef, reason: DestroyReason) -> None: ...


class ColdStarts:
    def __init__(self, slots: SharedSlots, limit: int) -> None:
        self._slots = slots
        self._limit = limit

    @contextlib.asynccontextmanager
    async def turn(self) -> AsyncIterator[None]:
        async with await self._slots.acquire("cold-start", limit=self._limit, wait_s=math.inf):
            yield


class SandboxProvisioning:
    def __init__(
        self,
        runtime: SandboxRuntime,
        sessions: async_sessionmaker[AsyncSession],
        *,
        quota: QuotaPolicy | Callable[[], Awaitable[QuotaPolicy]],
        allocation: AllocationPolicy | None = None,
        cache_s: float = 2.0,
        tenant_quota: TenantSandboxQuota | None = None,
        cold_starts: ColdStarts | None = None,
    ) -> None:
        self._runtime = runtime
        self._cold_starts = cold_starts
        self._sessions = sessions
        self._quota = quota
        self._tenant_quota = tenant_quota
        self._allocation = allocation or AllocationPolicy()
        self._cache_s = cache_s
        self._kinds: dict[BizType, SandboxKind] = {}
        self._addons: list[SandboxAddon] = []

    def register(self, kind: SandboxKind) -> None:
        self._kinds[kind.biz_type] = kind

    def register_addon(self, addon: SandboxAddon) -> None:
        self._addons.append(addon)

    def _kind(self, biz: BizRef) -> SandboxKind:
        try:
            return self._kinds[biz.biz_type]
        except KeyError as exc:
            raise LookupError(f"业务类型 {biz.biz_type} 没有登记") from exc

    async def ensure(self, biz: BizRef, req: Any) -> SandboxRef:
        kind = self._kind(biz)
        for _ in range(_MAX_ATTEMPTS):
            current = await self._read(lambda repo: repo.by_biz(biz, fresh=True))
            if current is not None and current.status is SandboxStatus.READY:
                if await self._still_usable(current):
                    await kind.attach(current.ref, req, created=False)
                    return current.ref
                await self.retire(current.ref, reason="broken")
                continue
            if current is not None and current.status is SandboxStatus.CREATING:
                return await self._bring_up(current, kind, kind.build(req, biz), req)
            await kind.admit(req)
            spec = kind.build(req, biz)
            try:
                allocated = await self._allocate(biz, spec, kind.share(req))
            except AccountConflict:
                continue
            if allocated.status is SandboxStatus.READY:
                continue
            return await self._bring_up(allocated, kind, spec, req)
        raise SandboxUnavailableError("沙箱分配反复冲突，请稍后重试")

    async def _allocate(
        self, biz: BizRef, spec: CreateSpec, sharing: Sharing | None
    ) -> UserSandbox:
        quota = self._quota if isinstance(self._quota, QuotaPolicy) else await self._quota()
        tenant_check = await self._tenant_quota() if self._tenant_quota is not None else None
        async with self._sessions() as session:
            repo = SandboxAccountRepository(session, cache_s=self._cache_s)
            account = await repo.load(biz.user_uuid)
            stale = account.bound(biz)
            if stale is not None and stale.status is SandboxStatus.RETIRING:
                account.unbind(biz)
            existing = {s.sandbox_uuid for s in account.sandboxes}
            sandbox = account.allocate(
                biz, spec, policy=self._allocation, quota=quota, sharing=sharing
            )
            if tenant_check is not None and sandbox.sandbox_uuid not in existing:
                refused = await tenant_check(session, biz.user_uuid)
                if refused:
                    raise QuotaExceeded(refused)
            await repo.save(account)
            await session.commit()
            return sandbox

    async def _bring_up(
        self, sandbox: UserSandbox, kind: SandboxKind, spec: CreateSpec, req: Any
    ) -> SandboxRef:
        ref = sandbox.ref
        try:
            async with self._cold_starts.turn() if self._cold_starts else contextlib.nullcontext():
                instance = await self._runtime.launch(sandbox.sandbox_uuid, spec)
                if instance.sandbox_state.settling:
                    instance = await self._runtime.await_settled(sandbox.sandbox_uuid)  # type: ignore[assignment]
                if instance is None or not instance.usable():
                    raise SandboxUnavailableError(f"沙箱 {sandbox.sandbox_uuid} 没有起来")
                await kind.attach(ref, req, created=True)
                await kind.ready(ref)
                # 逐个：登记的附加件，目前只有浏览器一个
                for addon in self._addons:
                    if addon.applies(req):
                        await addon.on_created(
                            ref, req, biz_type=kind.biz_type, user=sandbox.user_uuid
                        )
        except Exception as exc:
            logger.warning("沙箱 %s 没能就绪：%s", sandbox.sandbox_uuid, exc)
            await self.retire(ref, reason="broken")
            if isinstance(exc, LifecycleError | SandboxUnavailableError):
                raise SandboxUnavailableError(said(exc)) from exc
            raise
        await self._mutate(sandbox.user_uuid, lambda acc: _mark_ready(acc, sandbox.sandbox_uuid))
        return ref

    async def _still_usable(self, sandbox: UserSandbox) -> bool:
        try:
            instance = await self._runtime.get(sandbox.sandbox_uuid)
        except LifecycleError:
            return True
        return instance is not None and instance.usable()

    async def current(self, biz: BizRef) -> SandboxRef | None:
        sandbox = await self._read(lambda repo: repo.by_biz(biz))
        return sandbox.ref if sandbox is not None and sandbox.status.serving() else None

    async def current_of_user(self, biz: BizRef) -> SandboxRef | None:
        if (ref := await self.current(biz)) is not None:
            return ref
        sandbox = await self._read(lambda repo: repo.ready_of_user(biz.user_uuid, biz.biz_type))
        return sandbox.ref if sandbox is not None else None

    async def slot(self, biz: BizRef) -> int | None:
        sandbox = await self._read(lambda repo: repo.by_biz(biz, fresh=True))
        binding = sandbox.binding(biz) if sandbox is not None else None
        return binding.slot if binding is not None else None

    async def confirm_gone(self, biz: BizRef, ref: SandboxRef) -> bool:
        try:
            instance = await self._runtime.get(ref.sandbox_uuid)
        except LifecycleError:
            return False
        if instance is not None and not (
            instance.sandbox_state.leaving or instance.sandbox_state.broken
        ):
            return False
        await self.retire(ref, reason="broken")
        return True

    async def describe(self, ref: SandboxRef) -> UserSandbox | None:
        return await self._read(lambda repo: repo.describe(ref.sandbox_uuid))

    async def sandbox_uuids(self) -> set[UUID]:
        return await self._read(lambda repo: repo.sandbox_uuids())

    async def of_user(self, user_uuid: UUID) -> list[UserSandbox]:
        account = await self._read(lambda repo: repo.load(user_uuid))
        return account.sandboxes

    async def serving(self, biz_type: BizType) -> list[tuple[BizRef, SandboxRef]]:
        rows = await self._read(lambda repo: repo.bindings(biz_type))
        return [(biz, sb.ref) for biz, sb in rows if sb.status is SandboxStatus.READY]

    async def retire(self, ref: SandboxRef, *, reason: DestroyReason) -> None:
        owner = await self._read(lambda repo: repo.owner_of(ref.sandbox_uuid))
        if owner is None:
            await self._runtime.destroy(ref.sandbox_uuid, reason=reason)
            return
        await self._mutate(owner, lambda acc: _mark_retiring(acc, ref.sandbox_uuid))
        await self._before_retire(ref, reason)
        await self._runtime.destroy(ref.sandbox_uuid, reason=reason)
        await self._mutate(owner, lambda acc: acc.remove(ref.sandbox_uuid))

    async def _before_retire(self, ref: SandboxRef, reason: DestroyReason) -> None:
        # 逐个：登记的附加件，目前只有浏览器一个；一个失败不拦退役
        for addon in self._addons:
            try:
                await addon.before_retire(ref, reason)
            except Exception:
                logger.warning(
                    "沙箱 %s 退役前的附加件 %s 失败", ref.sandbox_uuid, addon, exc_info=True
                )

    async def release(self, biz: BizRef, *, reason: DestroyReason) -> None:
        try:
            vacant = await self._mutate(biz.user_uuid, lambda acc: acc.unbind(biz))
            if vacant is not None:
                await self.retire(vacant.ref, reason=reason)
        except Exception:
            logger.warning("释放业务 %s 失败，交给对账", biz, exc_info=True)

    async def retire_tenant(self, *, limit: int | None = None) -> tuple[int, bool]:
        retired, left = 0, False
        # 逐个：退役一个沙箱要导出登录态、删 OpenSandbox 上的 Pod，对方没有批量接口
        for sandbox_uuid in sorted(await self.sandbox_uuids()):
            if limit is not None and retired >= limit:
                return retired, True
            try:
                await self.retire(SandboxRef(sandbox_uuid), reason="tenant")
                retired += 1
            except Exception:
                left = True
                logger.warning("退役沙箱 %s 失败", sandbox_uuid, exc_info=True)
        return retired, left

    async def reap_orphans(self, biz_type: BizType, live_ids: Iterable[UUID]) -> int:
        live = set(live_ids)
        rows = await self._read(lambda repo: repo.bindings(biz_type))
        orphans = [biz for biz, _ in rows if biz.biz_id not in live]
        for biz in orphans:  # 逐个：各属不同的人，按人的账户加锁改；空下来的沙箱当场退役
            await self.release(biz, reason="orphan")
        return len(orphans)

    async def reconcile(self) -> None:
        # 逐个：删 OpenSandbox 上的沙箱，对方没有批量接口；一个失败不挡别的
        for sandbox in await self._read(lambda repo: repo.retiring()):
            try:
                await self._runtime.destroy(sandbox.sandbox_uuid, reason="manual")
                await self._mutate(sandbox.user_uuid, _remover(sandbox.sandbox_uuid))
            except Exception:
                logger.warning("重试退役沙箱 %s 失败", sandbox.sandbox_uuid, exc_info=True)
        known = await self.sandbox_uuids()
        for instance in await self._runtime.list():  # 逐个：同上
            if instance.sandbox_uuid not in known:
                logger.info("沙箱 %s 在供给里没有登记，按孤儿删掉", instance.sandbox_uuid)
                try:
                    await self._runtime.destroy(instance.sandbox_uuid, reason="orphan")
                except Exception:
                    logger.warning("删孤儿沙箱 %s 失败", instance.sandbox_uuid, exc_info=True)

    async def _read(self, fn: Callable[[SandboxAccountRepository], Awaitable[T]]) -> T:
        async with self._sessions() as session:
            return await fn(SandboxAccountRepository(session, cache_s=self._cache_s))

    async def _mutate(self, user_uuid: UUID, change: Callable[[SandboxAccount], T]) -> T:
        for _ in range(_MAX_ATTEMPTS):
            async with self._sessions() as session:
                repo = SandboxAccountRepository(session, cache_s=self._cache_s)
                account = await repo.load(user_uuid)
                result = change(account)
                try:
                    await repo.save(account)
                    await session.commit()
                except AccountConflict:
                    await session.rollback()
                    continue
                return result
        raise SandboxUnavailableError(f"{user_uuid} 的沙箱账户反复冲突，请稍后重试")


def _mark_ready(account: SandboxAccount, sandbox_uuid: UUID) -> None:
    sandbox = account.get(sandbox_uuid)
    if sandbox is None:
        raise SandboxUnavailableError(f"沙箱 {sandbox_uuid} 在就绪之前被退役了")
    sandbox.mark_ready()


def _remover(sandbox_uuid: UUID) -> Callable[[SandboxAccount], None]:
    return lambda account: account.remove(sandbox_uuid)


def _mark_retiring(account: SandboxAccount, sandbox_uuid: UUID) -> None:
    if account.get(sandbox_uuid) is not None:
        account.retire(sandbox_uuid)
