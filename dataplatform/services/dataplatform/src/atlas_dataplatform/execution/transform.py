"""TransformExecutor：把代码仓库里那条 SELECT 填上业务日期，发给 StarRocks 自己算进临时块。
数据一行都不经过执行器。"""

from __future__ import annotations

import asyncio

from ..catalog import CatalogService
from ..release import Filled
from ..runs import FailureKind, PriorAttempt, RunQueue
from ..warehouse import LoadState, Warehouse, WarehouseError, WarehouseErrorKind, Zone
from .executor import TaskFailure, Work

__all__ = ["StatementRunner", "TransformExecutor"]

POLL_S = 5.0


class StatementRunner:
    """发一条带标签的写入语句，等它算完：一边等一边看进度，卡住就停掉。"""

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
            # 停机、租约丢了、卡住：不等它了。停不掉也不要紧，它写的临时块会被丢掉
            statement.cancel()
            await asyncio.gather(statement, return_exceptions=True)
            raise
        error = statement.exception()
        if error is None:
            return
        if not (isinstance(error, WarehouseError) and error.kind is WarehouseErrorKind.UNREACHABLE):
            raise error
        # ★ 连接断了不等于没算完：按标签问，还在算就接着等
        await self._follow(work, label, zone, error)

    async def _look(self, work: Work, label: str) -> LoadState:
        status = await self._warehouse.status(label)
        await work.progress.saw(
            status.scanned, rows_written=status.rows, waiting_for="分析库在算这条语句"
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
        *,
        poll_s: float = POLL_S,
    ) -> None:
        self._catalog = catalog
        self._warehouse = warehouse
        self._queue = queue
        self._runner = StatementRunner(warehouse, poll_s=poll_s)

    async def takeover(self, work: Work, prior: PriorAttempt) -> Filled | None:
        """停掉重算通常几分钟，比判断「它到底写到哪了」简单可靠。"""
        if prior.external_ref:
            await self._warehouse.kill(work.staging.table.zone, prior.external_ref)
        return None

    async def fill(self, work: Work) -> Filled:
        code = work.task.code
        try:
            select = self._catalog.render(code, work.lease.biz_date)
        except KeyError:
            # 执行器比数据平台服务旧：这一版代码里还没有这张表的 SQL
            raise TaskFailure(FailureKind.CONFIG, f"这一版执行器里没有 {code} 的加工定义") from None
        label = f"run_{work.lease.tag}"
        await self._queue.note(work.lease, external_ref=label)
        await self._runner.run(
            work,
            asyncio.create_task(self._warehouse.insert(work.staging, select, label)),
            label,
        )
        return Filled()
