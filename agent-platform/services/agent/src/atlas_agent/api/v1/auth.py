from __future__ import annotations

from typing import TypedDict

from fastapi import APIRouter, Request

from ...auth.authz import PrincipalDep
from ...auth.dependency import uc_client
from ...auth.service import AuthService
from ...db.models import AppUser
from ...db.session import fetch_one
from ...deps import SessionDep, SettingsDep

router = APIRouter(tags=["auth"])

_FRESH_S = 5.0


class MeOut(TypedDict):
    id: str
    name: str
    account: str | None
    email: str | None
    dept: str | None
    operations: list[str]
    data_levels: dict[str, str]


@router.get("/me")
async def me(
    request: Request, principal: PrincipalDep, session: SessionDep, settings: SettingsDep
) -> MeOut:
    if (uc := uc_client(request)) is not None:
        await AuthService(session, settings, uc).require_active(principal.auth_uid, age_s=_FRESH_S)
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
