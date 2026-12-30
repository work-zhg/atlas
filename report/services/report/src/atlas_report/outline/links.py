from __future__ import annotations

from uuid import UUID

from ..settings import ReportSettings

__all__ = ["Links"]


class Links:
    def __init__(self, settings: ReportSettings) -> None:
        self._settings = settings

    def _to(self, path: str) -> str | None:
        base = self._settings.web_base_url.rstrip("/")
        return f"{base}{path}" if base else None

    def dashboard(self, dashboard_uuid: UUID) -> str | None:
        return self._to(f"/dashboards/{dashboard_uuid}")

    def editor(self, dashboard_uuid: UUID) -> str | None:
        return self._to(f"/dashboards/{dashboard_uuid}/edit")

    def datasets(self) -> str | None:
        return self._to("/datasets")
