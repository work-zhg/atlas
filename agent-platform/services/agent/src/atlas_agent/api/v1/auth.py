"""当前主体（权限设计 §12）。登录 / 登出在用户中心，网关把身份写进请求头（内网身份传递 §4）。"""

from __future__ import annotations

from typing import TypedDict

from fastapi import APIRouter

from ...auth.authz import PrincipalDep
from ...db.models import AppUser
from ...db.session import fetch_one
from ...deps import SessionDep

router = APIRouter(tags=["auth"])


class MeOut(TypedDict):
    id: str
    name: str
    account: str | None
    email: str | None
    #: 部门路径（一级部门 / 二级部门）
    dept: str | None
    operations: list[str]
    #: 数据权限领域：对各数据编码下全部数据的级别（前端据此显示「全部」视图）
    data_levels: dict[str, str]


@router.get("/me")
async def me(principal: PrincipalDep, session: SessionDep) -> MeOut:
    user = await fetch_one(session, AppUser, AppUser.user_uuid == principal.uid)
    return {
        "id": str(principal.uid),
        "name": user.name if user is not None else principal.name,
        "account": user.account if user is not None else None,
        "email": user.email if user is not None else None,
        "dept": user.dept_name if user is not None else None,
        "operations": sorted(principal.operations),
        "data_levels": dict(principal.data_levels),
    }
