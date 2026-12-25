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
    dept: str | None
    operations: list[str]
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
