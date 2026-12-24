"""管理接口 · 审计（要操作码 kms:audit）。

GET /v1/audit           按密钥、调用方、人、操作、类别、结果、租户、时间段筛，分页；默认最近 7 天
GET /v1/audit/callers   审计里出现过的调用方编码（含不在任何密钥上的）：筛选项
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TypedDict

from atlas_base import utcnow
from fastapi import APIRouter, Query

from ..audit import AuditFilter, AuditLog
from .deps import AdminDep, SessionDep
from .views import AuditEventOut, audit_view, parse_uuid

router = APIRouter(prefix="/v1/audit", tags=["audit"])


class AuditPageOut(TypedDict):
    items: list[AuditEventOut]
    total: int
    since: str


@router.get("")
async def list_audit(
    p: AdminDep,
    session: SessionDep,
    key: str | None = None,
    key_id: str | None = None,
    caller: str | None = None,
    actor_id: str | None = None,
    action: str | None = None,
    category: str | None = None,
    outcome: str | None = None,
    tenant_id: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    q: str | None = None,
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
) -> AuditPageOut:
    p.require_audit()
    start = since or utcnow() - timedelta(days=7)
    f = AuditFilter(
        key_uuid=parse_uuid(key_id),
        key_code=key or None,
        caller=caller or None,
        actor_uid=parse_uuid(actor_id),
        action=action or None,
        category=category or None,
        outcome=outcome or None,
        tenant_uuid=parse_uuid(tenant_id),
        since=start,
        until=until,
        q=q or None,
    )
    rows, total = await AuditLog(session).query(f, page=page, size=size)
    return {"items": [audit_view(e) for e in rows], "total": total, "since": start.isoformat()}


@router.get("/callers")
async def audit_callers(
    p: AdminDep, session: SessionDep, days: int = Query(30, ge=1, le=180)
) -> list[str]:
    p.require_audit()
    return await AuditLog(session).callers_seen(utcnow() - timedelta(days=days))
