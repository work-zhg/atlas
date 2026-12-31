from __future__ import annotations

from typing import TypedDict

from atlas_dataviews import Asker
from fastapi import APIRouter, Request

from ..access import AccessControl
from ..datasets import METRICS_MAX
from ..wiring import Report
from .deps import CallerDep, ReportDep

__all__ = ["ViewReaders", "router"]

router = APIRouter(prefix="/v1", tags=["我"])


class MeOut(TypedDict):
    """manager 是「报表配置」角色，platform 是「平台报表配置」角色。

    views 是有没有接分析库，metrics 是我能不能用平台的监控指标。
    """

    uid: str
    name: str
    account: str
    tenant_uuid: str
    manager: bool
    platform: bool
    views: bool
    metrics: bool
    max_metrics: int


@router.get("/me")
async def me(c: CallerDep, rp: ReportDep) -> MeOut:
    return {
        "uid": c.operator_uid,
        "name": c.name,
        "account": c.snapshot.account,
        "tenant_uuid": str(c.tenant_uuid),
        "manager": c.manager,
        "platform": c.platform,
        "views": rp.views.connected,
        "metrics": c.platform and rp.metrics.connected,
        "max_metrics": METRICS_MAX,
    }


class ViewReaders:
    def __init__(self, rp: Report) -> None:
        self._access = rp.access

    async def asker(self, request: Request) -> Asker:
        c = await self._access.caller(request.headers)
        AccessControl.require_manager(c)
        return c.asker

    async def platform(self, request: Request) -> None:
        AccessControl.require_platform(await self._access.caller(request.headers))
