"""调用记录（c4-model/modelgateway/code-calls.html）：管理员看本租户全部，个人只看自己 Key 的。

GET    /api/v1/calls?scope=mine|all&model&status&key_id&since&until&before&limit
GET    /api/v1/calls/summary?by=model|key|day&scope&since&until
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query

from ..auth import OperatorDep
from ..calls import CallFilter
from ..db.models import CallStatus
from ..errors import Forbidden
from ..keys import KeyService
from .deps import (
    CallsDep,
    KeysDep,
)
from .schemas import (
    CallsPage,
    CallSummaryOut,
)
from .views import (
    call_out,
)

CallsRouter = APIRouter(prefix="/api/v1", tags=["calls"])


async def _call_filter(
    operator: OperatorDep,
    keys: KeyService,
    scope: str,
    model: str | None,
    status: str | None,
    key_id: UUID | None,
    since: datetime | None,
    until: datetime | None,
) -> CallFilter:
    if scope == "all":
        if not operator.can_manage:
            raise Forbidden("看全部调用记录要模型管理权限（model:manage）")
        key_uuids = [key_id] if key_id else None
    else:
        mine = [k.uuid for k in await keys.user_keys(UUID(operator.uid))]
        key_uuids = [k for k in mine if key_id is None or k == key_id]
    return CallFilter(key_uuids=key_uuids, model=model, status=status, since=since, until=until)


@CallsRouter.get("/calls", response_model=CallsPage)
async def list_calls(
    operator: OperatorDep,
    keys: KeysDep,
    calls: CallsDep,
    scope: Literal["mine", "all"] = "mine",
    model: str | None = None,
    status: CallStatus | None = None,
    key_id: UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    before: datetime | None = None,
    limit: int = Query(default=50, ge=1, le=200),
) -> CallsPage:
    f = await _call_filter(operator, keys, scope, model, status, key_id, since, until)
    rows = await calls.page(f, limit=limit, before=before)
    return CallsPage(
        data=[call_out(r) for r in rows],
        next_before=rows[-1].started_at if len(rows) == limit else None,
    )


@CallsRouter.get("/calls/summary", response_model=list[CallSummaryOut])
async def calls_summary(
    operator: OperatorDep,
    keys: KeysDep,
    calls: CallsDep,
    by: Literal["model", "key", "day"] = "model",
    scope: Literal["mine", "all"] = "mine",
    since: datetime | None = None,
    until: datetime | None = None,
) -> list[CallSummaryOut]:
    f = await _call_filter(operator, keys, scope, None, None, None, since, until)
    rows = await calls.summary(f, by=by)
    names: dict[Any, str] = {}
    if by == "key":
        names = await keys.names([r["group"] for r in rows if r["group"] is not None])
    return [
        CallSummaryOut(
            **{**r, "group": str(r["group"])}, label=names.get(r["group"], str(r["group"]))
        )
        for r in rows
    ]
