"""参数写法的运营接口（/ops/v1/param-styles，只给运营中心：验运营签名，经系统代理转发）。

    GET        /param-catalog                    通用参数 + 全部写法（编辑写法、上架市场模型时用）
    GET|POST   /param-styles · GET|PUT|DELETE /param-styles/{code}

★ 写法是平台级的：企业侧只读（/api/v1/param-catalog，加线路时选）。
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.session import get_session
from ..styles import StyleInput, StyleService
from .market import Stamp
from .schemas import ParamCatalogOut, StyleCreate, StyleIn, StyleOut
from .views import generic_keys_out, style_out

__all__ = ["ops_router"]

PlatformSession = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _input(body: StyleIn) -> StyleInput:
    return StyleInput(
        name=body.name, description=body.description, base=body.base, templates=body.templates
    )


def ops_router() -> APIRouter:
    r = APIRouter(prefix="/ops/v1", tags=["ops-param-styles"])

    @r.get("/param-catalog", response_model=ParamCatalogOut)
    async def catalog(_: Stamp, session: PlatformSession) -> Any:
        rows = await StyleService(session).rows()
        return ParamCatalogOut(generic=generic_keys_out(), styles=[style_out(x) for x in rows])

    @r.get("/param-styles", response_model=list[StyleOut])
    async def list_styles(_: Stamp, session: PlatformSession) -> Any:
        return [style_out(x) for x in await StyleService(session).rows()]

    @r.post("/param-styles", response_model=StyleOut, status_code=201)
    async def create_style(body: StyleCreate, stamp: Stamp, session: PlatformSession) -> Any:
        row = await StyleService(session).create(body.code, _input(body), actor=stamp.who)
        return style_out(row)

    @r.get("/param-styles/{code}", response_model=StyleOut)
    async def get_style(code: str, _: Stamp, session: PlatformSession) -> Any:
        return style_out(await StyleService(session).get(code))

    @r.put("/param-styles/{code}", response_model=StyleOut)
    async def update_style(code: str, body: StyleIn, stamp: Stamp, session: PlatformSession) -> Any:
        return style_out(await StyleService(session).update(code, _input(body), actor=stamp.who))

    @r.delete("/param-styles/{code}")
    async def delete_style(code: str, stamp: Stamp, session: PlatformSession) -> dict[str, bool]:
        await StyleService(session).delete(code, actor=stamp.who)
        return {"deleted": True}

    return r
