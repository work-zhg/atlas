from __future__ import annotations

from typing import TypedDict

from atlas_base import iso
from fastapi import APIRouter, Response

from .deps import MessageDep, PersonDep, SessionDep

router = APIRouter(prefix="/v1/me", tags=["我的渠道账号"])


class MeOut(TypedDict):
    uid: str
    name: str
    manager: bool


class AccountOut(TypedDict):
    channel: str
    channel_name: str
    linked: bool
    display_name: str | None
    verified_at: str | None


class CodeOut(TypedDict):
    code: str
    expires_in: int


@router.get("")
async def me(p: PersonDep) -> MeOut:
    return {"uid": p.uid, "name": p.name, "manager": p.manager}


@router.get("/accounts")
async def my_accounts(p: PersonDep, ms: MessageDep, session: SessionDep) -> list[AccountOut]:
    mine = await ms.accounts(session).mine(p.uid)
    out: list[AccountOut] = []
    for spec in ms.channels.specs("app"):
        c = mine.get(spec.code)
        out.append(
            {
                "channel": spec.code,
                "channel_name": spec.name,
                "linked": c is not None,
                "display_name": c.display_name if c is not None else None,
                "verified_at": iso(c.verified_at) if c is not None and c.verified_at else None,
            }
        )
    return out


@router.post("/accounts/{channel}/code")
async def begin_verify(channel: str, p: PersonDep, ms: MessageDep, session: SessionDep) -> CodeOut:
    ms.channels.get(channel)
    code = await ms.accounts(session).begin_verify(p.uid, channel)
    return {"code": code, "expires_in": ms.settings.code_ttl_s}


@router.delete("/accounts/{channel}", status_code=204)
async def unlink(channel: str, p: PersonDep, ms: MessageDep, session: SessionDep) -> Response:
    await ms.accounts(session).unlink(p.uid, channel)
    return Response(status_code=204)
