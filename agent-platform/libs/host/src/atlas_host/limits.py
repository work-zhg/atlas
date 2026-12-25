from __future__ import annotations

from pydantic import Field

from ._model import Model

__all__ = ["DEFAULT_LIMITS", "TurnLimits"]

_Positive = Field(default=None, gt=0)


class TurnLimits(Model):
    idle_s: float | None = _Positive
    tool_idle_s: float | None = _Positive
    deadline_s: float | None = _Positive
    permission_wait_s: float | None = _Positive
    reconnect_window_s: float | None = _Positive

    def over(self, base: TurnLimits) -> TurnLimits:
        merged = base.model_dump()
        merged.update(self.model_dump(exclude_none=True))
        return TurnLimits(**merged)

    def is_complete(self) -> bool:
        return self.idle_s is not None and self.tool_idle_s is not None


DEFAULT_LIMITS = TurnLimits(idle_s=120, tool_idle_s=600)
