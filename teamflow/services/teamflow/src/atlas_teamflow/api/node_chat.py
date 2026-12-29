from __future__ import annotations

from typing import Any, TypedDict
from uuid import UUID, uuid4

from fastapi import APIRouter, Header
from pydantic import BaseModel, Field

from ..access import Action
from ..errors import Forbidden
from ..i18n import t
from .deps import AccessDep, PrincipalDep, ServicesDep

__all__ = ["router"]

router = APIRouter(prefix="/api/v1", tags=["node-chat"])


class MessageIn(BaseModel):
    content: list[dict[str, Any]] = Field(min_length=1)
    idempotency_key: str | None = None


class HandbackIn(BaseModel):
    note: str = ""


async def _executor(svc: Any, access: Any, p: Any, process_id: UUID, node_id: str) -> None:
    proc = await svc.process.get(process_id)
    await access.require(p, Action.PROCESS_RUN, proc.team_uuid)
    n = await svc.process.node(proc, node_id)
    if p.uid not in await svc.process.executors(proc, n):
        raise Forbidden("NOT_EXECUTOR", t("access.executorOnly"))


class MessageSentOut(TypedDict):
    run_id: str


@router.post("/processes/{process_id}/nodes/{node_id}/messages", status_code=202)
async def send_message(
    process_id: UUID,
    node_id: str,
    body: MessageIn,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> MessageSentOut:
    await _executor(svc, access, p, process_id, node_id)
    key = body.idempotency_key or idempotency_key or str(uuid4())
    run_id = await svc.collab.send_human(process_id, node_id, body.content, author=p.uid, idem=key)
    return {"run_id": run_id}


@router.post("/processes/{process_id}/nodes/{node_id}/takeover")
async def take_over(
    process_id: UUID, node_id: str, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> dict[str, bool]:
    await _executor(svc, access, p, process_id, node_id)
    await svc.collab.take_over(process_id, node_id, actor=p.uid)
    return {"ok": True}


@router.post("/processes/{process_id}/nodes/{node_id}/handback")
async def hand_back(
    process_id: UUID,
    node_id: str,
    body: HandbackIn,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
) -> dict[str, bool]:
    await _executor(svc, access, p, process_id, node_id)
    await svc.collab.hand_back(process_id, node_id, body.note, actor=p.uid)
    return {"ok": True}
