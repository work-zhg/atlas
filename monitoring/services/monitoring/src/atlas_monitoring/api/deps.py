from __future__ import annotations

from typing import Annotated

from atlas_opsapi import OperatorStamp
from fastapi import Depends, Query, Request

__all__ = ["PREFIX", "Limit", "Offset", "Operator", "Search", "verified"]

PREFIX = "/monitoring"

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
Search = Annotated[str, Query(max_length=60)]


async def _operator(request: Request) -> str:
    stamp: OperatorStamp = await request.app.state.ops_guard.verify(request)
    return stamp.operator_name or stamp.who


Operator = Annotated[str, Depends(_operator)]
verified = Depends(_operator)
