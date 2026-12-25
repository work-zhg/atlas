from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import SkillAudit

__all__ = ["AuditLog"]


class AuditLog:
    @staticmethod
    def record(
        session: AsyncSession,
        *,
        actor: str,
        action: str,
        target_kind: str,
        target_id: str,
        **detail: Any,
    ) -> None:
        session.add(
            SkillAudit(
                actor=actor,
                action=action,
                target_kind=target_kind,
                target_id=target_id,
                detail={k: v for k, v in detail.items() if v is not None},
            )
        )
