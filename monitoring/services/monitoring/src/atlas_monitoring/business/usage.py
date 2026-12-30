from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID

from atlas_tenancy import SystemReason, TenantOwned, TenantScope
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import Sessions
from .access import AccessControl
from .catalog import CatalogBook
from .freshness import oldest
from .model import BizAlert, BizChannel, BizMessage, Rule, RuleState, Source

__all__ = ["CompanyUsage", "UsageBoard"]


@dataclass(frozen=True)
class _Counts:
    rules: dict[UUID, int]
    running: dict[UUID, int]
    firing: dict[UUID, int]
    channels: dict[UUID, int]
    notices: dict[UUID, int]


@dataclass(frozen=True)
class CompanyUsage:
    tenant_uuid: UUID
    name: str
    rules: int
    running: int
    firing: int
    channels: int
    notices: int
    evaluated_at: datetime | None
    data_until: date | None
    failures: int
    problem: str | None


class UsageBoard:
    def __init__(
        self,
        sessions: Sessions,
        *,
        catalogs: CatalogBook,
        access: AccessControl,
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._catalogs = catalogs
        self._access = access
        self._clock = clock

    async def page(
        self, *, search: str, failing: bool, offset: int, limit: int
    ) -> tuple[list[CompanyUsage], int]:
        names = await self._access.companies()
        stmt = select(Source)
        if search:
            wanted = [u for u, name in names.items() if search.casefold() in name.casefold()]
            stmt = stmt.where(Source.tenant_uuid.in_(wanted))
        if failing:
            stmt = stmt.where(Source.failures > 0)
        with TenantScope.system(SystemReason.OPS):
            async with self._sessions() as s:
                total = await s.scalar(select(func.count()).select_from(stmt.subquery()))
                rows = await s.scalars(
                    stmt.order_by(Source.failures.desc(), Source.id).offset(offset).limit(limit)
                )
                sources = [*rows]
                counted = await self._count(s, [x.tenant_uuid for x in sources])
        tables = (await self._catalogs.of(sources[0].provider)).names if sources else frozenset()
        return [_usage(x, names, counted, tables) for x in sources], total or 0

    async def _count(self, s: AsyncSession, companies: list[UUID]) -> _Counts:
        an_hour_ago = self._clock() - timedelta(hours=1)

        async def of(model: type[TenantOwned], *where: ColumnElement[bool]) -> dict[UUID, int]:
            rows = await s.execute(
                select(model.tenant_uuid, func.count())
                .where(model.tenant_uuid.in_(companies), *where)
                .group_by(model.tenant_uuid)
            )
            return {tenant: n for tenant, n in rows}

        return _Counts(
            rules=await of(Rule),
            running=await of(Rule, Rule.state == RuleState.ON.value),
            firing=await of(BizAlert, BizAlert.open_key.is_not(None)),
            channels=await of(BizChannel),
            notices=await of(BizMessage, BizMessage.created_at > an_hour_ago),
        )


def _usage(
    source: Source, names: dict[UUID, str], counted: _Counts, tables: frozenset[str]
) -> CompanyUsage:
    tenant = source.tenant_uuid
    return CompanyUsage(
        tenant,
        names.get(tenant, ""),
        rules=counted.rules.get(tenant, 0),
        running=counted.running.get(tenant, 0),
        firing=counted.firing.get(tenant, 0),
        channels=counted.channels.get(tenant, 0),
        notices=counted.notices.get(tenant, 0),
        evaluated_at=source.evaluated_at,
        data_until=oldest(source.data_dates, tables),
        failures=source.failures,
        problem=source.problem,
    )
