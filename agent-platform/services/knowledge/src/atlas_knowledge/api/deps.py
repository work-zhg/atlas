from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access.auth import Principal, current_principal
from ..db.session import get_session
from ..runtime import Runtime

__all__ = ["PrincipalDep", "RuntimeDep", "SessionDep"]


def get_runtime(request: Request) -> Runtime:
    return request.app.state.runtime  # type: ignore[no-any-return]


#: scope="function"：请求事务在响应发出之前提交（不然调用方拿到 200 时库里可能还没写）
SessionDep = Annotated[AsyncSession, Depends(get_session, scope="function")]
RuntimeDep = Annotated[Runtime, Depends(get_runtime)]
PrincipalDep = Annotated[Principal, Depends(current_principal)]
