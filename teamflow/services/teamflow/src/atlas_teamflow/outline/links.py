from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

__all__ = ["Links"]


class Links:
    def __init__(self, base_url: Callable[[], str]) -> None:
        self._base_url = base_url

    def _to(self, path: str) -> str | None:
        base = self._base_url().rstrip("/")
        return f"{base}{path}" if base else None

    def template(self, template_uuid: UUID) -> str | None:
        return self._to(f"/team/templates/{template_uuid}")

    def project(self, project_uuid: UUID) -> str | None:
        return self._to(f"/projects/{project_uuid}")

    def staffing(self, project_uuid: UUID) -> str | None:
        return self._to(f"/projects/{project_uuid}/config")

    def flow(self, process_uuid: UUID) -> str | None:
        return self._to(f"/flows/{process_uuid}")

    def team(self, team_uuid: UUID) -> str | None:
        return self._to(f"/team?team={team_uuid}")
