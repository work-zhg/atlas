from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ReminderKind, ReminderSetting
from ..db.session import fetch_one

__all__ = ["Preferences", "ReminderPreferences"]


@dataclass(frozen=True)
class Preferences:
    waiting: bool = True
    ended: bool = True

    def wants(self, kind: ReminderKind) -> bool:
        return self.waiting if kind == "waiting" else self.ended


class ReminderPreferences:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def of(self, uid: UUID) -> Preferences:
        row = await fetch_one(self._session, ReminderSetting, ReminderSetting.user_uuid == uid)
        return Preferences(row.waiting, row.ended) if row is not None else Preferences()

    async def save(self, uid: UUID, wanted: Preferences) -> None:
        values = {"waiting": wanted.waiting, "ended": wanted.ended}
        await self._session.execute(
            insert(ReminderSetting)
            .values(tenant_uuid=TenantScope.require(), user_uuid=uid, **values)
            .on_conflict_do_update(
                constraint="uk_reminder_setting_user", set_={**values, "updated_at": func.now()}
            )
        )
