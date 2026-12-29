from __future__ import annotations

from typing import Annotated
from uuid import UUID

from atlas_base import current_context, new_request_id
from atlas_opsapi import OperatorStamp
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import RequestMeta
from ..db.session import get_session
from ..wiring import Kms

__all__ = [
    "KmsDep",
    "Operator",
    "SessionDep",
    "operator",
    "operator_meta",
    "request_id",
    "uuid_header",
]

SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]


def _kms(request: Request) -> Kms:
    return request.app.state.kms


KmsDep = Annotated[Kms, Depends(_kms)]


async def operator(request: Request) -> OperatorStamp:
    stamp: OperatorStamp = await request.app.state.ops_guard.verify(request)
    return stamp


Operator = Annotated[OperatorStamp, Depends(operator)]


def uuid_header(request: Request, name: str) -> UUID | None:
    try:
        return UUID(request.headers.get(name) or "")
    except ValueError:
        return None


def request_id() -> str:
    here = current_context()
    return here.request_id if here else new_request_id()


def operator_meta(kms: Kms, op: OperatorStamp) -> RequestMeta:
    return RequestMeta(
        actor_uid=op.operator_uuid,
        actor_name=op.operator_name or None,
        request_id=request_id(),
        instance=kms.settings.instance,
    )
