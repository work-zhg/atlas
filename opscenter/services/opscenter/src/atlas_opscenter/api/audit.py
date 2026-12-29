from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from atlas_servicekit import Said
from fastapi import APIRouter
from pydantic import BaseModel

from ..audit import ACTIONS, AuditFilter, AuditLog, Category, Outcome, outcome_of, who_shown
from ..db.models import AuditEntry
from ..gateway import SystemRegistry
from ..i18n import t
from .deps import AuditorDep, ClientDep, SessionDep

router = APIRouter(prefix="/api/audit", tags=["audit"])


class CategoryOut(BaseModel):
    code: Category
    label: Said


class AuditEntryOut(BaseModel):
    id: UUID
    at: datetime
    operator_id: UUID | None
    operator: Said | None
    action: str
    action_label: Said
    module: str | None
    target: Said | None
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
        return known.label, who_shown(entry.target)
    code, _, path = (entry.target or "").partition(" ")
    system = registry.get(code)
    said = t("audit.ofSystem", system=system.name if system else code, action=known.label)
    return said, path or None


def _out(entry: AuditEntry, registry: SystemRegistry) -> AuditEntryOut:
    label, target = _describe(entry, registry)
    known = ACTIONS.get(entry.action)
    return AuditEntryOut(
        id=entry.audit_uuid,
        at=entry.at,
        operator_id=entry.operator_uuid,
        operator=who_shown(entry.operator_name, entry.operator_uuid),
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
