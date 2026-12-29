from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Annotated
from uuid import UUID

from atlas_tenancy import TenantScope, parse_tenant
from fastapi import Depends, Request
from starlette.requests import HTTPConnection

from ..db.session import SessionDep
from ..errors import Unauthorized
from ..i18n import t
from ..outbound import CallIdentity, use_identity
from ..settings import Settings, get_settings
from .principal import HUMAN_CALLERS, Principal
from .service import AuthService

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

__all__ = ["calling_app", "current_principal", "principal_of", "uc_client"]


def uc_client(request: HTTPConnection):
    return request.app.state.uc


def _uuid(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(raw.strip())
    except ValueError as exc:
        raise Unauthorized(t("auth.badHeader")) from exc


async def current_principal(
    request: Request,
    session: SessionDep,
    settings: Annotated[Settings, Depends(get_settings)],
) -> Principal:
    return await principal_of(request, session, settings)


async def calling_app(request: Request) -> str:
    caller = (request.headers.get("x-caller-app") or "").strip()
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if not caller or caller in HUMAN_CALLERS or tenant is None:
        raise Unauthorized(t("internal.appsOnly"))
    TenantScope.bind(tenant)
    return caller


async def principal_of(
    conn: HTTPConnection, session: AsyncSession, settings: Settings
) -> Principal:
    h = conn.headers
    uid = _uuid(h.get("x-uid"))
    if uid is None:
        raise Unauthorized(t("common.signInFirst"))
    auth_uid = _uuid(h.get("x-auth-uid")) or uid
    tenant = (h.get("x-tenant-id") or "").strip() or None
    caller = (h.get("x-caller-app") or "").strip() or "unknown"
    use_identity(CallIdentity(uid=uid, auth_uid=auth_uid, tenant_id=tenant))
    uc = uc_client(conn)
    principal = await AuthService(session, settings, uc).resolve(
        uid, auth_uid, caller_app=caller, tenant_id=tenant
    )
    if uc is not None:
        judged = principal.auth_uid

        async def data_check(code: str, data_id: str) -> str:
            return await uc.data_check(code, data_id, judged)

        principal = replace(principal, data_check=data_check)
    use_identity(CallIdentity(uid=uid, auth_uid=auth_uid, tenant_id=principal.tenant_id))
    return principal
