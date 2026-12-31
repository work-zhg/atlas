from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import httpx
from atlas_servicekit import internal_client

from ..errors import Unavailable
from ..i18n import t
from ..rules.table import RESERVED

__all__ = ["ORIGIN", "AlertmanagerClient", "Incoming"]

logger = logging.getLogger(__name__)

ORIGIN = "business"


@dataclass(frozen=True)
class Incoming:
    rule_uuid: UUID
    hit: int
    labels: dict[str, str]
    started_at: datetime
    suppressed: bool = False

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> Incoming | None:
        labels = {str(k): str(v) for k, v in data["labels"].items()}
        if labels.get("origin") != ORIGIN:
            return None
        try:
            rule_uuid, hit = UUID(labels["rule"]), int(labels["hit"])
        except (KeyError, ValueError):
            return None
        status = data.get("status")
        return cls(
            rule_uuid,
            hit,
            {k: v for k, v in labels.items() if k not in RESERVED},
            datetime.fromisoformat(data["startsAt"]),
            isinstance(status, Mapping) and status.get("state") == "suppressed",
        )


class AlertmanagerClient:
    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = internal_client("alertmanager", base_url, timeout=5.0, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def firing(self) -> list[Incoming]:
        found = await self._call("GET", "/api/v2/alerts", params={"active": "true"})
        return [one for a in found if (one := Incoming.read(a)) is not None]

    async def silence(
        self, labels: Mapping[str, str], *, start: datetime, end: datetime, who: str, reason: str
    ) -> str:
        body = {
            "matchers": [
                {"name": k, "value": v, "isRegex": False, "isEqual": True}
                for k, v in sorted(labels.items())
            ],
            "startsAt": start.isoformat(),
            "endsAt": end.isoformat(),
            "createdBy": who,
            "comment": reason,
        }
        return str((await self._call("POST", "/api/v2/silences", json=body))["silenceID"])

    async def unsilence(self, silence_id: str) -> None:
        await self._call("DELETE", f"/api/v2/silence/{silence_id}", missing_ok=True)

    async def _call(
        self, method: str, path: str, *, missing_ok: bool = False, **options: Any
    ) -> Any:
        try:
            response = await self._http.request(method, path, **options)
            if not (missing_ok and response.status_code == httpx.codes.NOT_FOUND):
                response.raise_for_status()
            return response.json() if response.content else None
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Alertmanager 连接失败：%r", exc)
            raise Unavailable("ALERTMANAGER_UNREACHABLE", t("alertmanager.unavailable")) from exc
