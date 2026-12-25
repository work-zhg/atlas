from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from ..audit import ACTIONS, AuditFilter, AuditLog, Category, Outcome, outcome_of
from ..db.models import AuditEntry
from ..gateway import SystemRegistry
from .deps import AuditorDep, ClientDep, SessionDep

router = APIRouter(prefix="/api/audit", tags=["audit"])


class CategoryOut(BaseModel):
    code: Category
    label: str


class AuditEntryOut(BaseModel):
    id: UUID
    at: datetime
    operator_id: UUID | None
    operator: str | None
    action: str
    action_label: str
    module: str | None
    target: str | None
    tenant_id: UUID | None
    detail: dict[str, Any] | None
    outcome: Outcome
    settles_later: bool
    finished_at: datetime | None


def _describe(entry: AuditEntry, registry: SystemRegistry) -> tuple[str, str | None]:
    known = ACTIONS.get(entry.action)
    if known is None:
        return entry.action, entry.target
    if known.category is not Category.SYSTEM:
        return known.label, entry.target
    code, _, path = (entry.target or "").partition(" ")
    system = registry.get(code)
    return f"{system.name if system else code} · {known.label}", path or None


def _out(entry: AuditEntry, registry: SystemRegistry) -> AuditEntryOut:
    label, target = _describe(entry, registry)
    known = ACTIONS.get(entry.action)
    return AuditEntryOut(
        id=entry.audit_uuid,
        at=entry.at,
        operator_id=entry.operator_uuid,
        operator=entry.operator_name,
        action=entry.action,
        action_label=label,
        module=entry.module,
        target=target,
        tenant_id=entry.tenant_uuid,
        detail=entry.detail,
        outcome=outcome_of(entry),
        settles_later=known is not None and known.unsettled is Outcome.RUNNING,
        finished_at=entry.finished_at,
    )


@router.get("/categories")
async def list_categories(_: AuditorDep) -> list[CategoryOut]:
    return [CategoryOut(code=c, label=c.label) for c in Category]


@router.get("")
async def list_audit(
    _: AuditorDep,
    session: SessionDep,
    client: ClientDep,
    category: Category | None = None,
    module: str | None = None,
    tenant: UUID | None = None,
    operator: UUID | None = None,
    before: datetime | None = None,
    limit: int = 50,
) -> list[AuditEntryOut]:
    rows = await AuditLog.search(
        session, AuditFilter(category, module, tenant, operator, before, limit)
    )
    return [_out(r, client.registry) for r in rows]
