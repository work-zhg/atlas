"""Notices：发跟着事务走、处理时进入企业。"""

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
    """一个进程一份。多副本用 RedisRuntime.notices，单副本、测试用 Notices.local()。"""

    def __init__(self, bus: NoticeBus) -> None:
        self._bus = bus

    @classmethod
    def local(cls, broker: LocalBroker | None = None) -> Notices:
        """进程内版本，规矩和行为一样，不经过 Redis。几份共用一个 broker 就相当于几个副本。"""
        return cls(NoticeBus(LocalTransport(broker)))

    @property
    def bus(self) -> NoticeBus:
        return self._bus

    def start(self) -> None:
        self._bus.start()

    async def stop(self) -> None:
        await self._bus.stop()

    async def settle(self) -> None:
        """等已经发出的都处理完。给测试用，只对进程内版本有意义。"""
        await self._bus.settle()

    # ── 发

    def after_commit(self, session: AsyncSession, notice: Notice, *ids: UUID | str) -> None:
        """这个事务提交后发。ids 不给 = 这个范围里的全部。

        在写库的同一个事务里调；会话当前不在事务里说明已经提交过了，马上就发。
        """
        hold(session.sync_session, self._bus, notice, self._tenant(notice), ids)

    async def send(self, notice: Notice, *ids: UUID | str) -> bool:
        """马上发：没有事务，或者事务已经提交。发不出去不抛（有兜底），返回假。"""
        return await self._bus.publish(notice, ids, tenant=self._tenant(notice))

    # ── 收

    def on(
        self,
        notice: Notice,
        handle: Callable[[Signal], Awaitable[None]],
        *,
        catch_up: Callable[[CatchUpReason], Awaitable[None]],
    ) -> None:
        """登记「收到怎么办」「漏了怎么补」。

        按企业的通知，handle 在那个企业里执行。catch_up 不知道是哪个企业漏了，执行时不在任何企业里：
        清掉整份缓存，或者跑一遍巡检（自己逐个进入企业）。
        """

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
        """等当前企业的某一个编号：先建好它，再去库里看，然后 wait。"""
        return self._bus.watch(notice, subject, tenant=self._tenant(notice))

    async def wait_for[T](
        self,
        notice: Notice,
        subject: UUID | str,
        check: Callable[[], Awaitable[T | None]],
        *,
        timeout_s: float | None = None,
    ) -> T | None:
        """等到 check() 给出结果：收到通知马上查，平时每隔兜底时间自己查一次。到点返回 None。"""
        return await self._bus.wait_for(
            notice, subject, check, tenant=self._tenant(notice), timeout_s=timeout_s
        )

    @staticmethod
    def _tenant(notice: Notice) -> UUID | None:
        return TenantScope.require() if notice.scope is NoticeScope.TENANT else None
