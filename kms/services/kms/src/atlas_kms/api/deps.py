"""接口依赖：数据库会话、组合根、管理员、审计用的请求身份。

★ 管理接口经 API 网关进来：网关验过访问 JWT、校过 CSRF，写上 X-Uid、X-Tenant-Id
  （外部带来的早被清掉）。
★ scope="function"：请求事务在响应发出之前提交（管理操作和它的审计在同一个事务里）。
"""

from __future__ import annotations

import secrets
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AdminPrincipal
from ..audit import RequestMeta
from ..db.session import get_session
from ..wiring import Kms

__all__ = ["AdminDep", "KmsDep", "SessionDep", "admin_meta", "request_id", "uuid_header"]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _kms(request: Request) -> Kms:
    return request.app.state.kms  # type: ignore[no-any-return]


KmsDep = Annotated[Kms, Depends(_kms)]


async def current_admin(request: Request, kms: KmsDep) -> AdminPrincipal:
    return await kms.authz.get(request.headers)


AdminDep = Annotated[AdminPrincipal, Depends(current_admin)]


def uuid_header(request: Request, name: str) -> UUID | None:
    try:
        return UUID(request.headers.get(name) or "")
    except ValueError:
        return None


def request_id(request: Request) -> str:
    return (request.headers.get("x-request-id") or f"r-{secrets.token_hex(4)}")[:64]


def admin_meta(request: Request, kms: Kms, p: AdminPrincipal) -> RequestMeta:
    return RequestMeta(
        actor_uid=p.uid,
        actor_name=p.name or p.account or None,
        tenant_uuid=p.tenant_uuid,
        request_id=request_id(request),
        instance=kms.settings.instance,
    )
