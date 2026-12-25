from __future__ import annotations

from typing import Annotated
from uuid import UUID

from atlas_base import current_context, new_request_id
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AdminPrincipal
from ..audit import RequestMeta
from ..db.session import get_session
from ..wiring import Kms

__all__ = ["AdminDep", "KmsDep", "SessionDep", "admin_meta", "request_id", "uuid_header"]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _kms(request: Request) -> Kms:
    return request.app.state.kms


KmsDep = Annotated[Kms, Depends(_kms)]


async def current_admin(request: Request, kms: KmsDep) -> AdminPrincipal:
    return await kms.authz.get(request.headers)


AdminDep = Annotated[AdminPrincipal, Depends(current_admin)]


def uuid_header(request: Request, name: str) -> UUID | None:
    try:
        return UUID(request.headers.get(name) or "")
    except ValueError:
        return None


def request_id() -> str:
    here = current_context()
    return here.request_id if here else new_request_id()


def admin_meta(request: Request, kms: Kms, p: AdminPrincipal) -> RequestMeta:
    return RequestMeta(
        actor_uid=p.uid,
        actor_name=p.name or p.account or None,
        tenant_uuid=p.tenant_uuid,
        request_id=request_id(),
        instance=kms.settings.instance,
    )
