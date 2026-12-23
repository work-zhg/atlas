"""一整套装好的数据平台，给各个用例用。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from atlas_dataplatform.catalog import TableInfo
from atlas_dataplatform.db.session import Sessions
from atlas_dataplatform.execution import Worker
from atlas_dataplatform.runs import RunStatus, TaskRun
from atlas_dataplatform.settings import PlatformSettings
from atlas_dataplatform.warehouse import WarehouseAccount, WarehouseRole
from atlas_dataplatform.wiring import DataPlatform
from atlas_kmsclient import KmsClient, LocalKms
from atlas_kube import KubeApi
from business import Business
from fakes import Clock, FakeKube, FakeRegistry, FakeWarehouse, beijing

D = date(2026, 12, 22)


@dataclass
class World:
    dp: DataPlatform
    business: Business
    warehouse: FakeWarehouse
    kube: FakeKube
    registry: FakeRegistry
    clock: Clock

    @classmethod
    async def build(
        cls, sessions: Sessions, business: Business, *, registered: bool = True, **overrides: Any
    ) -> World:
        """registered=False：刚装好，业务库还没登记。"""
        warehouse, registry = overrides.pop("warehouse", None) or FakeWarehouse(), FakeRegistry()
        clock = Clock(beijing("2026-12-23 02:00"))
        dp = DataPlatform.build(
            PlatformSettings(),
            **{
                "sessions": sessions,
                "kms": KmsClient(LocalKms()),
                "warehouse": warehouse,
                "registry": registry,
                "clock": clock,
            }
            | overrides,
        )
        await dp.accounts.save({r: WarehouseAccount(f"dp_{r}", f"pw-{r}") for r in WarehouseRole})
        await dp.catalog.load_repo()
        if registered:
            await dp.catalog.register_source(business.spec)
        return cls(dp, business, warehouse, FakeKube(), registry, clock)

    async def aclose(self) -> None:
        await self.dp.aclose()

    def worker(self, slots: int = 20) -> Worker:
        self.dp.settings.worker_slots = slots
        kube = KubeApi(token=lambda: "t", transport=self.kube.transport()).namespace("atlas-sync")
        return self.dp.worker(kube, poll_s=0.01)

    async def table(self, code: str) -> TableInfo:
        return (await self.dp.catalog.tables())[code]

    async def runs(self, batch_uuid: Any = None) -> dict[str, TaskRun]:
        """最近一个批次的运行，按任务名。"""
        if batch_uuid is None:
            batches, _ = await self.dp.schedule.batches(kind=None, offset=0, limit=1)
            batch_uuid = batches[0].batch_uuid
        codes = {t.task_uuid: t.code for t in (await self.dp.catalog.graph()).tasks.values()}
        rows = (await self.dp.queue.of_batches([batch_uuid]))[batch_uuid]
        return {codes[r.task_uuid]: r for r in rows}

    async def statuses(self, batch_uuid: Any = None) -> dict[str, RunStatus]:
        return {c: RunStatus(r.status) for c, r in (await self.runs(batch_uuid)).items()}

    async def drive(self, worker: Worker | None = None, rounds: int = 12) -> None:
        """调度、执行交替推进，直到没有活。"""
        worker = worker or self.worker()
        quiet = 0
        # 逐个：调度走一步、执行做完，再走下一步
        for _ in range(rounds):
            released = await self.dp.schedule.advance()
            taken = await worker.take()
            await worker.idle()
            # 补数据这一轮开了批次，下一轮才放行：连着两轮没动静才算完
            quiet = 0 if released or taken else quiet + 1
            if quiet == 2:
                break
        await self.dp.schedule.advance()
