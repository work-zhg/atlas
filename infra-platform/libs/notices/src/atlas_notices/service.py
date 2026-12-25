from __future__ import annotations

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from uuid import UUID

from atlas_redis import (
    CatchUpReason,
    LocalBroker,
    LocalTransport,
    Notice,
    NoticeBus,
    NoticeScope,
    Signal,
    Watch,
)
from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from .outbox import hold

__all__ = ["Notices"]


class Notices:
    def __init__(self, bus: NoticeBus) -> None:
        self._bus = bus

    @classmethod
    def local(cls, broker: LocalBroker | None = None) -> Notices:
        return cls(NoticeBus(LocalTransport(broker)))

    @property
    def bus(self) -> NoticeBus:
        return self._bus

    def start(self) -> None:
        self._bus.start()

    async def stop(self) -> None:
        await self._bus.stop()

    async def settle(self) -> None:
        await self._bus.settle()

    def after_commit(self, session: AsyncSession, notice: Notice, *ids: UUID | str) -> None:
        hold(session.sync_session, self._bus, notice, self._tenant(notice), ids)

    async def send(self, notice: Notice, *ids: UUID | str) -> bool:
        return await self._bus.publish(notice, ids, tenant=self._tenant(notice))

    def on(
        self,
        notice: Notice,
        handle: Callable[[Signal], Awaitable[None]],
        *,
        catch_up: Callable[[CatchUpReason], Awaitable[None]],
    ) -> None:
        async def handle_inside(signal: Signal) -> None:
            with TenantScope.isolated():
                if signal.tenant is None:
                    await handle(signal)
                else:
                    with TenantScope.enter(signal.tenant):
                        await handle(signal)

        async def catch_up_outside(reason: CatchUpReason) -> None:
            with TenantScope.isolated():
                await catch_up(reason)

        self._bus.on(notice, handle_inside, catch_up=catch_up_outside)

    def watch(self, notice: Notice, subject: UUID | str) -> AbstractAsyncContextManager[Watch]:
        return self._bus.watch(notice, subject, tenant=self._tenant(notice))

    async def wait_for[T](
        self,
        notice: Notice,
        subject: UUID | str,
        check: Callable[[], Awaitable[T | None]],
        *,
        timeout_s: float | None = None,
    ) -> T | None:
        return await self._bus.wait_for(
            notice, subject, check, tenant=self._tenant(notice), timeout_s=timeout_s
        )

    @staticmethod
    def _tenant(notice: Notice) -> UUID | None:
        return TenantScope.require() if notice.scope is NoticeScope.TENANT else None
