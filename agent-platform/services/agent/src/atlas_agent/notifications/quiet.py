from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, StringConstraints

__all__ = ["QuietHours"]

type _Clock = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class QuietHours(BaseModel):
    """免打扰时段，按本人的时区；start 比 end 晚 = 跨过零点。"""

    model_config = ConfigDict(frozen=True)

    start: _Clock
    end: _Clock

    def until(self, moment: datetime, timezone: str) -> datetime | None:
        zone = ZoneInfo(timezone)
        local = moment.astimezone(zone)
        now = f"{local:%H:%M}"
        overnight = self.start > self.end
        inside = now >= self.start or now < self.end if overnight else self.start <= now < self.end
        if not inside:
            return None
        hour, minute = map(int, self.end.split(":"))
        ends = local.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0)
        if now >= self.end:
            ends += timedelta(days=1)
        return ends.astimezone(UTC)
