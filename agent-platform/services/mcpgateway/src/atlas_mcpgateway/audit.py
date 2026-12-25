from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import McpAudit

__all__ = ["AuditLog"]


class AuditLog:
    @staticmethod
    def record(
        session: AsyncSession, *, actor: str, action: str, target: str, **detail: Any
    ) -> None:
        session.add(McpAudit(actor=actor, action=action, target=target, detail=detail))
