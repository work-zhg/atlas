from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

if TYPE_CHECKING:
    from ..settings import Settings

__all__ = ["Channel", "NoticeRules", "TaskLimits"]

type Channel = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,31}$")]


class NoticeRules(BaseModel):
    """有结果、等本人处理时一定通知；另外两种可以选。站内一定有，channels 只列别的渠道。"""

    model_config = ConfigDict(frozen=True)

    channels: list[Channel] = Field(default_factory=list, max_length=8)
    on_failed: bool = True
    every_run: bool = False


@dataclass(frozen=True)
class TaskLimits:
    min_interval: timedelta
    max_enabled: int

    @classmethod
    def of(cls, settings: Settings) -> TaskLimits:
        return cls(
            min_interval=timedelta(minutes=settings.schedule_min_interval_minutes),
            max_enabled=settings.schedule_max_enabled_per_user,
        )
