"""OutletService：开通、关闭、清数据、补视图（c4-model/dataplatform/code-outlet.html）。

每一步都能重复做，断在哪里就从头再做一遍。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from atlas_tenancy import SystemReason, TenantScope

from ..catalog import CatalogService
from ..db.session import Sessions
from ..errors import Conflict
from ..warehouse import ReaderLimits, Warehouse
from .credential import OutletCredential
from .model import OutletStatus, account_name, database_name
from .readers import ReaderConnection, ReaderRegistry
from .repository import ClosedTenants, OutletRepository
from .views import ViewTemplate

__all__ = ["OutletService", "ReaderAddress"]

logger = logging.getLogger(__name__)

CONNECTION_NAME = "平台数据"


@dataclass(frozen=True)
class ReaderAddress:
    """报表平台连分析库用的地址，和给每个企业的上限。"""

    host: str
    port: int
    limits: ReaderLimits


class OutletService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        catalog: CatalogService,
        warehouse: Warehouse,
        registry: ReaderRegistry,
        closed: ClosedTenants,
        address: Callable[[], ReaderAddress],
    ) -> None:
        """address：每次现取，运营中心改了上限下一次开通就生效。"""
        self._sessions = sessions
        self._catalog = catalog
        self._warehouse = warehouse
        self._registry = registry
        self.closed = closed
        self._address = address

    async def _views(self) -> ViewTemplate:
        return ViewTemplate([*(await self._catalog.tables()).values()])

    # ───────────────────────────── 开通

    async def open(self, tenant_uuid: UUID, *, wait: bool = True) -> bool:
        """建库 → 建视图 → 建只读账号并授权 → 登记到报表平台。

        wait=False：别人正在开通这个企业就不做，返回 False。
        """
        if await self.closed.get(tenant_uuid) is not None:
            raise Conflict("TENANT_CLOSED", "这个企业已经关闭，不能再开通")
        with TenantScope.enter(tenant_uuid):
            async with self._sessions() as lock, lock.begin():
                if not await OutletRepository(lock).lock(tenant_uuid, wait=wait):
                    return False
                async with self._sessions() as s, s.begin():
                    await OutletRepository(s).begin(tenant_uuid)
                views = await self._views()
                database = database_name(tenant_uuid)
                # ★ 每次都换新密码：数据平台不留密码，重做时拿不出旧的
                reader = OutletCredential.generate(tenant_uuid)
                await self._apply(views, tenant_uuid)
                target = self._address()
                await self._warehouse.upsert_reader(
                    reader.account, reader.password, database, target.limits
                )
                connection_uuid = await self._registry.register(
                    tenant_uuid,
                    ReaderConnection(
                        CONNECTION_NAME,
                        target.host,
                        target.port,
                        database,
                        reader.account,
                        reader.password,
                    ),
                )
                async with self._sessions() as s, s.begin():
                    await OutletRepository(s).opened(
                        tenant_uuid, version=views.version(), connection_uuid=connection_uuid
                    )
        logger.info("企业 %s 的发布库开好了", tenant_uuid)
        return True

    async def _apply(self, views: ViewTemplate, tenant_uuid: UUID) -> None:
        # 视图要建在已经有的表上：第一批数据还没跑出来时，先建空表
        # 逐个：发布出去的表，只有几张；已经有的只是核对一眼列
        for table in views.tables:
            await self._warehouse.ensure(table.spec())
        await self._warehouse.create_database(database_name(tenant_uuid))
        await self._warehouse.replace_views(database_name(tenant_uuid), views.render(tenant_uuid))

    # ───────────────────────────── 对账

    async def reconcile(self, limit: int) -> int:
        """开通到一半的接着做；新表上线、加了列的，给每个企业换成新的一版视图。返回处理了几个。"""
        views = await self._views()
        version = views.version()
        async with self._sessions() as s:
            with TenantScope.system(SystemReason.SWEEP):
                stale = await OutletRepository(s).stale(version, limit)
        done = 0
        # 逐个：视图是每个企业各一组，分析库没有「给所有库换视图」的语句；一轮最多 limit 个
        for tenant_uuid, status in stale:
            try:
                done += (
                    await self.open(tenant_uuid, wait=False)
                    if status is OutletStatus.OPENING
                    else await self._refresh_views(tenant_uuid, views, version)
                )
            except Exception:
                # 一个企业不成不影响别的：下一轮再做
                logger.exception("企业 %s 的发布库没对好", tenant_uuid)
        return done

    async def _refresh_views(self, tenant_uuid: UUID, views: ViewTemplate, version: str) -> bool:
        with TenantScope.enter(tenant_uuid):
            async with self._sessions() as s, s.begin():
                repo = OutletRepository(s)
                if not await repo.lock(tenant_uuid, wait=False):
                    return False
                outlet = await repo.get(tenant_uuid)
                if outlet is None or outlet.status != OutletStatus.OPEN.value:
                    return False  # 刚关闭
                await self._apply(views, tenant_uuid)
                await repo.views_applied(tenant_uuid, version)
        return True

    # ───────────────────────────── 关闭

    async def close(self, tenant_uuid: UUID) -> None:
        """先撤连接、删账号和发布库，读的人立刻读不到；再记进已关闭名单，之后的同步不再要它的行。"""
        if await self.closed.get(tenant_uuid) is not None:
            return
        with TenantScope.enter(tenant_uuid):
            async with self._sessions() as lock, lock.begin():
                await OutletRepository(lock).lock(tenant_uuid, wait=True)
                async with self._sessions() as s, s.begin():
                    await OutletRepository(s).closing(tenant_uuid)
                await self._registry.revoke(tenant_uuid)
                await self._warehouse.drop_reader(account_name(tenant_uuid))
                await self._warehouse.drop_database(database_name(tenant_uuid))
                await self.closed.add(tenant_uuid)
        logger.info("企业 %s 的发布库关了", tenant_uuid)

    async def purge(self, tenant_uuid: UUID, *, tables: int) -> tuple[list[str], bool]:
        """删原始库、加工库里这个企业的行，一次最多几张表，记着清到哪张了。

        返回（这次清了哪几张，还有没有剩）。
        """
        record = await self.closed.get(tenant_uuid)
        if record is None:
            raise Conflict("TENANT_NOT_CLOSED", "先关闭，再清数据")
        if record.purged_at is not None:
            return [], False
        return await self._purge_from(tenant_uuid, record.purge_cursor, tables)

    async def _purge_from(
        self, tenant_uuid: UUID, cursor: str, limit: int
    ) -> tuple[list[str], bool]:
        left = sorted(
            (t for t in (await self._catalog.tables()).values() if t.code > cursor),
            key=lambda t: t.code,
        )
        batch, remaining = left[:limit], len(left) > limit
        # 逐个：一张表一条 DELETE，一次最多 limit 张
        for table in batch:
            await self._warehouse.delete_tenant_rows(table.spec(), tenant_uuid)
        last = batch[-1].code if batch else cursor
        await self.closed.progressed(tenant_uuid, last, done=not remaining)
        return [t.code for t in batch], remaining

    async def sweep(self, tenant_uuid: UUID) -> None:
        """再清一遍：关闭的那一刻正在跑的同步、加工，可能在清完之后又把它的行换了上去。"""
        remaining, cursor = True, ""
        while remaining:
            codes, remaining = await self._purge_from(tenant_uuid, cursor, 50)
            cursor = codes[-1] if codes else cursor
        await self.closed.swept(tenant_uuid)
