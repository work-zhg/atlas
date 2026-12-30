from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_tenancy import SystemReason, TenantScope

from ..catalog import CatalogService
from ..db.session import Sessions
from ..errors import Conflict, PlatformError
from ..i18n import t
from ..warehouse import ReaderLimits, Warehouse
from .credential import OutletCredential
from .model import OutletStatus, account_name, alert_account_name, database_name
from .readers import AlertRegistry, ReaderConnection, ReaderRegistry
from .repository import ClosedTenants, OutletRepository
from .views import ViewTemplate

__all__ = ["OutletService", "ReaderAddress"]

logger = logging.getLogger(__name__)

CONNECTION_NAME = t("outlet.connection")


@dataclass(frozen=True)
class ReaderAddress:
    host: str
    port: int
    limits: ReaderLimits
    alert_limits: ReaderLimits


class OutletService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        catalog: CatalogService,
        warehouse: Warehouse,
        registry: ReaderRegistry,
        alerts: AlertRegistry,
        alert_catalog: Callable[[], dict[str, Any]],
        closed: ClosedTenants,
        address: Callable[[], ReaderAddress],
    ) -> None:
        self._sessions = sessions
        self._catalog = catalog
        self._warehouse = warehouse
        self._registry = registry
        self._alerts = alerts
        self._alert_catalog = alert_catalog
        self.closed = closed
        self._address = address

    async def _views(self) -> ViewTemplate:
        return ViewTemplate([*(await self._catalog.tables()).values()])

    async def open(self, tenant_uuid: UUID, *, wait: bool = True) -> bool:
        if await self.closed.get(tenant_uuid) is not None:
            raise Conflict("TENANT_CLOSED", t("tenant.closed"))
        with TenantScope.enter(tenant_uuid):
            async with self._sessions() as lock, lock.begin():
                if not await OutletRepository(lock).lock(tenant_uuid, wait=wait):
                    return False
                async with self._sessions() as s, s.begin():
                    await OutletRepository(s).begin(tenant_uuid)
                views = await self._views()
                database = database_name(tenant_uuid)
                await self._apply(views, tenant_uuid)
                target = self._address()
                connection = await self._reader(
                    account_name(tenant_uuid), database, target, target.limits
                )
                connection_uuid = await self._registry.register(tenant_uuid, connection)
                async with self._sessions() as s, s.begin():
                    await OutletRepository(s).opened(
                        tenant_uuid, version=views.version(), connection_uuid=connection_uuid
                    )
                await self._offer_alerts(tenant_uuid)
        logger.info("企业 %s 的发布库开好了", tenant_uuid)
        return True

    async def _reader(
        self, account: str, database: str, target: ReaderAddress, limits: ReaderLimits
    ) -> ReaderConnection:
        reader = OutletCredential.generate(account)
        await self._warehouse.upsert_reader(reader.account, reader.password, database, limits)
        return ReaderConnection(
            CONNECTION_NAME,
            target.host,
            target.port,
            database,
            reader.account,
            reader.password,
        )

    async def _offer_alerts(self, tenant_uuid: UUID) -> bool:
        if not self._alerts.installed:
            return False
        target = self._address()
        try:
            connection = await self._reader(
                alert_account_name(tenant_uuid),
                database_name(tenant_uuid),
                target,
                target.alert_limits,
            )
            await self._alerts.register(tenant_uuid, connection)
        except Exception:
            logger.exception("企业 %s 的告警账号没登记好，过一会儿再登记", tenant_uuid)
            return False
        async with self._sessions() as s, s.begin():
            await OutletRepository(s).alert_registered(tenant_uuid)
        return True

    async def _apply(self, views: ViewTemplate, tenant_uuid: UUID) -> None:
        # 逐个：发布出去的表，只有几张；已经有的只是核对一眼列
        for table in views.tables:
            await self._warehouse.ensure(table.spec())
        await self._warehouse.create_database(database_name(tenant_uuid))
        await self._warehouse.replace_views(database_name(tenant_uuid), views.render(tenant_uuid))

    async def reconcile(self, limit: int) -> int:
        views = await self._views()
        version = views.version()
        async with self._sessions() as s:
            with TenantScope.system(SystemReason.SWEEP):
                stale = await OutletRepository(s).stale(
                    version, limit, alerts=self._alerts.installed
                )
        done = 0
        # 逐个：视图是每个企业各一组，分析库没有「给所有库换视图」的语句；一轮最多 limit 个
        for tenant_uuid, status in stale:
            try:
                done += (
                    await self.open(tenant_uuid, wait=False)
                    if status is OutletStatus.OPENING
                    else await self._catch_up(tenant_uuid, views, version)
                )
            except Exception:
                logger.exception("企业 %s 的发布库没对好", tenant_uuid)
        return done

    async def publish_alerts(self) -> None:
        if not self._alerts.installed:
            return
        try:
            await self._alerts.publish(self._alert_catalog())
        except PlatformError as exc:
            logger.warning("告警的指标目录没推过去，过一会儿再推：%s", exc.message)

    async def _catch_up(self, tenant_uuid: UUID, views: ViewTemplate, version: str) -> bool:
        with TenantScope.enter(tenant_uuid):
            async with self._sessions() as lock, lock.begin():
                repo = OutletRepository(lock)
                if not await repo.lock(tenant_uuid, wait=False):
                    return False
                outlet = await repo.get(tenant_uuid)
                if outlet is None or outlet.status != OutletStatus.OPEN.value:
                    return False
                if outlet.views_version != version:
                    await self._apply(views, tenant_uuid)
                    async with self._sessions() as s, s.begin():
                        await OutletRepository(s).views_applied(tenant_uuid, version)
                if not self._alerts.installed or outlet.alert_registered_at is not None:
                    return True
                return await self._offer_alerts(tenant_uuid)

    async def close(self, tenant_uuid: UUID) -> None:
        if await self.closed.get(tenant_uuid) is not None:
            return
        with TenantScope.enter(tenant_uuid):
            async with self._sessions() as lock, lock.begin():
                await OutletRepository(lock).lock(tenant_uuid, wait=True)
                async with self._sessions() as s, s.begin():
                    await OutletRepository(s).closing(tenant_uuid)
                await self._registry.revoke(tenant_uuid)
                if self._alerts.installed:
                    await self._alerts.revoke(tenant_uuid)
                await self._warehouse.drop_reader(account_name(tenant_uuid))
                await self._warehouse.drop_reader(alert_account_name(tenant_uuid))
                await self._warehouse.drop_database(database_name(tenant_uuid))
                await self.closed.add(tenant_uuid)
        logger.info("企业 %s 的发布库关了", tenant_uuid)

    async def purge(self, tenant_uuid: UUID, *, tables: int) -> tuple[list[str], bool]:
        record = await self.closed.get(tenant_uuid)
        if record is None:
            raise Conflict("TENANT_NOT_CLOSED", t("tenant.notClosed"))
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
        remaining, cursor = True, ""
        while remaining:
            codes, remaining = await self._purge_from(tenant_uuid, cursor, 50)
            cursor = codes[-1] if codes else cursor
        await self.closed.swept(tenant_uuid)
