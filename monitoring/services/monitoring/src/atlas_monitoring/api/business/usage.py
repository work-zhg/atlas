from __future__ import annotations

from typing import TypedDict
from uuid import UUID

from atlas_base import iso
from fastapi import APIRouter

from ...business import Business
from ...business.usage import CompanyUsage
from ..deps import PREFIX, Limit, Offset, Search, verified
from .deps import day_text

__all__ = ["UsageRoutes"]


class CompanyUsageOut(TypedDict):
    tenant_uuid: UUID
    name: str
    rules: int
    running: int
    firing: int
    channels: int
    notices: int
    evaluated_at: str | None
    data_until: str | None
    failures: int
    error: str | None


class UsageLimitsOut(TypedDict):
    rules: int
    channels: int
    notices: int


class UsageOut(TypedDict):
    data: list[CompanyUsageOut]
    total: int
    limits: UsageLimitsOut


class UsageRoutes:
    def __init__(self, business: Business) -> None:
        self._b = business
        self.router = APIRouter(prefix=PREFIX, dependencies=[verified])
        self.router.add_api_route("/business/usage", self.list, methods=["GET"])

    async def list(
        self, search: Search = "", failing: bool = False, limit: Limit = 20, offset: Offset = 0
    ) -> UsageOut:
        """各企业业务告警的用量和最近一次算没算成；只有数量，没有规则叫什么、数是多少。

        notices 是最近一小时发了几条。
        """
        rows, total = await self._b.usage.page(
            search=search.strip(), failing=failing, offset=offset, limit=limit
        )
        settings = self._b.settings
        return {
            "data": [_company(x) for x in rows],
            "total": total,
            "limits": {
                "rules": settings.biz_max_rules,
                "channels": settings.biz_max_channels,
                "notices": settings.biz_notices_per_hour,
            },
        }


def _company(x: CompanyUsage) -> CompanyUsageOut:
    return {
        "tenant_uuid": x.tenant_uuid,
        "name": x.name,
        "rules": x.rules,
        "running": x.running,
        "firing": x.firing,
        "channels": x.channels,
        "notices": x.notices,
        "evaluated_at": iso(x.evaluated_at) if x.evaluated_at else None,
        "data_until": day_text(x.data_until),
        "failures": x.failures,
        "error": x.problem,
    }
