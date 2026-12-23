from __future__ import annotations

from typing import Any

from atlas_appconfig import AppConfig, LiveParams

from .logs import apply_levels
from .settings import ServiceSettings

__all__ = ["ServiceParams"]


class ServiceParams(LiveParams):
    """系统参数的刷新（atlas_appconfig 的 LiveParams），加上「日志级别改了马上用上」。"""

    def __init__(
        self, settings: ServiceSettings, config: AppConfig, *, poll_s: float = 5.0
    ) -> None:
        super().__init__(settings, config, poll_s=poll_s, on_change=self._changed)
        self._service = settings

    async def start(self) -> None:
        await super().start()
        apply_levels(self._service)

    def _changed(self, name: str, _value: Any) -> None:
        if name.startswith("log."):
            apply_levels(self._service)
