from __future__ import annotations

from uuid import UUID

from ...settings import MonitoringSettings

__all__ = ["Links"]


class Links:
    def __init__(self, settings: MonitoringSettings) -> None:
        self._settings = settings

    def _to(self, path: str) -> str | None:
        base = self._settings.biz_page_url.rstrip("/")
        return f"{base}{path}" if base else None

    def rule(self, rule_uuid: UUID) -> str | None:
        return self._to(f"/rules/{rule_uuid}")

    def alerts(self) -> str | None:
        return self._to("/alerts")

    def channels(self) -> str | None:
        return self._to("/channels")
