"""管理动作的审计（§10）。★ 不记 Key 原文。"""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from .db.models import McpAudit

__all__ = ["AuditLog"]


class AuditLog:
    """只追加；调用方在**同一个 session** 里记，随业务写入一起提交。"""

    @staticmethod
    def record(
        session: AsyncSession, *, actor: str, action: str, target: str, **detail: Any
    ) -> None:
        session.add(McpAudit(actor=actor, action=action, target=target, detail=detail))
