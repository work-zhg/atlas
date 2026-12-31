from __future__ import annotations

import asyncio

from ..catalog import CatalogService
from ..i18n import t
from ..release import Filled, ReleaseService
from ..runs import FailureKind, PriorAttempt, RunQueue
from ..warehouse import LoadState, Warehouse, WarehouseError, WarehouseErrorKind, Zone
from .executor import TaskFailure, Work

__all__ = ["StatementRunner", "TransformExecutor"]

POLL_S = 5.0


class StatementRunner:
    def __init__(self, warehouse: Warehouse, *, poll_s: float = POLL_S) -> None:
        self._warehouse = warehouse
        self._poll = poll_s

    async def run(self, work: Work, statement: asyncio.Task[None], label: str) -> None:
        zone = work.staging.table.zone
        try:
            while True:
                done, _ = await asyncio.wait([statement], timeout=self._poll)
                if done:
                    break
                await self._look(work, label)
        except BaseException:
            statement.cancel()
            await asyncio.gather(statement, return_exceptions=True)
            raise
        error = statement.exception()
        if error is None:
            return
        if not (isinstance(error, WarehouseError) and error.kind is WarehouseErrorKind.UNREACHABLE):
            raise error
        await self._follow(work, label, zone, error)

    async def _look(self, work: Work, label: str) -> LoadState:
        status = await self._warehouse.status(label)
        await work.progress.saw(
            status.scanned, rows_written=status.rows, waiting_for=t("warehouse.waiting")
        )
        return status.state

    async def _follow(self, work: Work, label: str, zone: Zone, error: WarehouseError) -> None:
        while (state := await self._look(work, label)) is LoadState.RUNNING:
            await asyncio.sleep(self._poll)
        if state is not LoadState.FINISHED:
            raise error


class TransformExecutor:
    copies = False

    def __init__(
        self,
        catalog: CatalogService,
        warehouse: Warehouse,
        queue: RunQueue,
        releases: ReleaseService,
        *,
        poll_s: float = POLL_S,
    ) -> None:
        self._catalog = catalog
        self._warehouse = warehouse
        self._queue = queue
        self._releases = releases
        self._runner = StatementRunner(warehouse, poll_s=poll_s)

    async def takeover(self, work: Work, prior: PriorAttempt) -> Filled | None:
        if prior.external_ref:
            await self._warehouse.kill(work.staging.table.zone, prior.external_ref)
        return None

    async def fill(self, work: Work) -> Filled:
        code = work.task.code
        try:
            select = self._catalog.render(code, work.lease.biz_date)
        except KeyError:
            raise TaskFailure(FailureKind.CONFIG, t("run.noDefinition", code=code)) from None
        await self._releases.stage(work.staging)
        label = f"run_{work.lease.tag}"
        await self._queue.note(work.lease, external_ref=label)
        await self._runner.run(
            work,
            asyncio.create_task(self._warehouse.insert(work.staging, select, label)),
            label,
        )
        return Filled()
