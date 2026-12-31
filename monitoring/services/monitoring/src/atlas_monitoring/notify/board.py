from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable
from uuid import UUID

from atlas_tenancy import TenantScope
from prometheus_client.core import GaugeMetricFamily, Metric
from prometheus_client.registry import Collector
from sqlalchemy import select

from ..db.session import Sessions
from .model import Channel

__all__ = ["NotifyBoard"]


class NotifyBoard(Collector):
    def __init__(self, sessions: Sessions, platform: Callable[[], Awaitable[UUID | None]]) -> None:
        self._sessions = sessions
        self._platform = platform
        self._failures: dict[str, int] = {}

    async def refresh(self) -> None:
        tenant = await self._platform()
        if tenant is None:
            return
        with TenantScope.enter(tenant):
            async with self._sessions() as s:
                rows = await s.execute(select(Channel.name, Channel.failures))
                self._failures = {name: failures for name, failures in rows}

    def describe(self) -> Iterable[Metric]:
        return ()

    def collect(self) -> Iterable[Metric]:
        family = GaugeMetricFamily(
            "notify_consecutive_failures", "平台企业的通知渠道连续发送失败次数", labels=["channel"]
        )
        for name, count in self._failures.items():
            family.add_metric([name], count)
        yield family
