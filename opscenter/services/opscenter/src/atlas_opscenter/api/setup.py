"""SetupRoutes：汇总的初始化项（开通页、注册设置页、新租户初始化页都用），对一个企业补做初始化。

★ Atlas 通用助手配置的查看、修改不在这里：那是 Atlas 的内容，经系统代理到 Atlas 的运营接口。
"""

from __future__ import annotations

from typing import TypedDict
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from ..setup import SetupCatalog, SetupItemOut
from ..tenants import OperationOut, TenantOps
from .deps import ClientDep, SessionDep, TenantReadDep, TenantWriteDep

SetupRoutes = APIRouter(prefix="/api", tags=["tenants"])


class SetupIn(BaseModel):
    #: 要补做的项 {系统编码: {初始化项: true}}
    setup: dict[str, dict[str, bool]]


class SetupItemsOut(TypedDict):
    items: list[SetupItemOut]
    unavailable: list[str]


@SetupRoutes.get("/setup/items")
async def setup_items(_: TenantReadDep, client: ClientDep) -> SetupItemsOut:
    """各系统的初始化项（开通页、注册设置页、新租户初始化页、补做初始化）。按开通的先后排好。"""
    items, unavailable = await SetupCatalog(client).items()
    return {"items": [i.view() for i in items], "unavailable": unavailable}


@SetupRoutes.post("/tenants/{tenant_id}/setup", status_code=202)
async def setup_tenant(
    tenant_id: UUID, body: SetupIn, p: TenantWriteDep, session: SessionDep, client: ClientDep
) -> OperationOut:
    """对已有企业补做初始化：只做这个企业还没做过的项。"""
    return await TenantOps(session, client).setup(tenant_id, body.setup, p.who)
