from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from atlas_base import DEFAULT_TIMEZONE
from atlas_tenancy import TenantScope
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import AppUser, ReminderKind, ReminderSetting
from ..db.session import fetch_one
from .quiet import QuietHours

__all__ = ["NotificationSettings", "Preferences"]


@dataclass(frozen=True)
class Preferences:
    waiting: bool = True
    ended: bool = True
    default_channels: tuple[str, ...] | None = None
    quiet: QuietHours | None = None

    def wants(self, kind: ReminderKind) -> bool:
        return self.waiting if kind == "waiting" else self.ended


class NotificationSettings:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def of(self, uid: UUID) -> Preferences:
        row = await fetch_one(self._session, ReminderSetting, ReminderSetting.user_uuid == uid)
        if row is None:
            return Preferences()
        channels, quiet = row.default_channels, row.quiet_hours
        return Preferences(
            waiting=row.waiting,
            ended=row.ended,
            default_channels=None if channels is None else tuple(channels),
            quiet=None if quiet is None else QuietHours.model_validate(quiet),
        )

    async def timezone_of(self, uid: UUID) -> str:
        known = await self._session.scalar(select(AppUser.timezone).where(AppUser.user_uuid == uid))
        return known or DEFAULT_TIMEZONE

    async def save(self, uid: UUID, wanted: Preferences) -> None:
        channels, quiet = wanted.default_channels, wanted.quiet
        values = {
            "waiting": wanted.waiting,
            "ended": wanted.ended,
            "default_channels": None if channels is None else list(channels),
            "quiet_hours": None if quiet is None else quiet.model_dump(),
        }
        await self._session.execute(
            insert(ReminderSetting)
            .values(tenant_uuid=TenantScope.require(), user_uuid=uid, **values)
            .on_conflict_do_update(
                constraint="uk_reminder_setting_user", set_={**values, "updated_at": func.now()}
            )
        )
