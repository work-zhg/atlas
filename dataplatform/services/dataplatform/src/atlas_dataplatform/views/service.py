from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from uuid import UUID

from atlas_base import SOURCE_LOCALE
from atlas_dataviews import DataView, ViewKind
from atlas_tenancy import SystemReason, TenantScope

from ..catalog import (
    CLOSED_NAME,
    CLOSED_TENANT,
    CatalogProblem,
    CatalogService,
    TableInfo,
)
from ..db.session import Sessions
from ..errors import Conflict
from ..i18n import t
from ..warehouse import Warehouse
from .definition import definitions, problems
from .publisher import ViewPublisher
from .repository import ClosedTenants, Pending, RegistrationRepository
from .usercenter import Tenant, ViewGrants

__all__ = ["RETRY_AFTER", "ViewService"]

logger = logging.getLogger(__name__)

RETRY_AFTER = timedelta(minutes=5)


class ViewService:
    def __init__(
        self,
        sessions: Sessions,
        *,
        catalog: CatalogService,
        warehouse: Warehouse,
        grants: ViewGrants,
        closed: ClosedTenants,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._catalog = catalog
        self._warehouse = warehouse
        self._grants = grants
        self._publisher = ViewPublisher(catalog, warehouse)
        self._clock = clock
        self.closed = closed
        self.views = {v.name: v for v in definitions(catalog.topics.files)}

    def check(self) -> None:
        if found := problems([*self.views.values()]):
            raise CatalogProblem("视图定义校验失败：\n" + "\n".join(found))

    async def publish(self) -> list[str]:
        return await self._publisher.publish()

    async def open(self, tenant_uuid: UUID) -> None:
        if await self.closed.get(tenant_uuid) is not None:
            raise Conflict("TENANT_CLOSED", t("tenant.closed"))
        await self._want([(tenant_uuid, v.name) for v in self._of(ViewKind.TENANT)])
        try:
            await self._register(await self._grants.tenants(), 100, tenant_uuid=tenant_uuid)
        except Exception:
            logger.exception("企业 %s 的数据视图没登记上，过一会儿再登记", tenant_uuid)

    async def register_missing(self, limit: int) -> int:
        gone = {*await self.closed.all()}
        tenants = [x for x in await self._grants.tenants() if x.tenant_uuid not in gone]
        await self._want([(x.tenant_uuid, v.name) for x in tenants for v in self._for(x)])
        return await self._register(tenants, limit)

    def _of(self, kind: ViewKind) -> list[DataView]:
        return [v for v in self.views.values() if v.kind is kind]

    def _for(self, tenant: Tenant) -> list[DataView]:
        return [*self.views.values()] if tenant.platform else self._of(ViewKind.TENANT)

    async def _want(self, wanted: Sequence[tuple[UUID, str]]) -> None:
        if not wanted:
            return
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s, s.begin():
                await RegistrationRepository(s).add_missing(wanted, self._clock())

    async def _register(
        self, tenants: Sequence[Tenant], limit: int, *, tenant_uuid: UUID | None = None
    ) -> int:
        known = {x.tenant_uuid: x for x in tenants}
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s, s.begin():
                claimed = await RegistrationRepository(s).claim(
                    limit, self._clock(), RETRY_AFTER, tenant_uuid=tenant_uuid
                )
        done = 0
        # 逐个：用户中心按企业登记，一家企业的几张视图一次写完；只有刚开通的企业和新发布的视图才有
        for pending in claimed:
            done += await self._register_one(known.get(pending.tenant_uuid), pending)
        return done

    async def _register_one(self, tenant: Tenant | None, pending: Pending) -> int:
        titles = {n: self.views[n].title[SOURCE_LOCALE] for n in pending.views if n in self.views}
        why = None
        if tenant is None:
            why = str(t("tenant.unknown"))
        else:
            try:
                await self._grants.register(tenant, titles)
            except Exception as exc:
                logger.exception("企业 %s 的数据视图没登记上", pending.tenant_uuid)
                why = str(exc)
        with TenantScope.system(SystemReason.SWEEP):
            async with self._sessions() as s, s.begin():
                repo = RegistrationRepository(s)
                if why is None:
                    await repo.done(pending, self._clock())
                else:
                    await repo.failed(pending, why, self._clock())
        return int(why is None)

    async def close(self, tenant_uuid: UUID) -> None:
        await self.closed.add(tenant_uuid)

    async def purge(self, tenant_uuid: UUID, *, tables: int) -> tuple[list[str], bool]:
        record = await self.closed.get(tenant_uuid)
        if record is None:
            raise Conflict("TENANT_NOT_CLOSED", t("tenant.notClosed"))
        if record.purged_at is not None:
            return [], False
        return await self._purge_from(tenant_uuid, record.purge_cursor, tables, "closed")

    async def sweep(self, tenant_uuid: UUID) -> None:
        remaining, cursor = True, ""
        while remaining:
            codes, remaining = await self._purge_from(tenant_uuid, cursor, 50, "swept")
            cursor = codes[-1] if codes else cursor
        await self.closed.swept(tenant_uuid)

    async def _purge_from(
        self, tenant_uuid: UUID, cursor: str, limit: int, mark: str
    ) -> tuple[list[str], bool]:
        tables = await self._purge_order()
        codes = [x.code for x in tables]
        start = codes.index(cursor) + 1 if cursor in codes else 0
        batch, remaining = tables[start : start + limit], len(tables) > start + limit
        # 逐个：一张表一条 DELETE，一次最多 limit 张
        for table in batch:
            if table.code in self._totals:
                await self._warehouse.absorb(
                    table.spec(),
                    tenant_uuid,
                    {"tenant_uuid": CLOSED_TENANT, "tenant_name": CLOSED_NAME},
                    f"{mark}_{tenant_uuid.hex}_{table.code}"[:64],
                )
            await self._warehouse.delete_tenant_rows(table.spec(), tenant_uuid)
        last = batch[-1].code if batch else cursor
        await self.closed.progressed(tenant_uuid, last, done=not remaining)
        return [x.code for x in batch], remaining

    @property
    def _totals(self) -> set[str]:
        return {v.name for v in self._of(ViewKind.PLATFORM)}

    async def _purge_order(self) -> list[TableInfo]:
        return sorted(
            (await self._catalog.tables()).values(),
            key=lambda x: (x.code not in self._totals, x.code),
        )
