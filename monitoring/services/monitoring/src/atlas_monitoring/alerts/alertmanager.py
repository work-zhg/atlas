from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from atlas_servicekit import internal_client

from ..errors import Unavailable

__all__ = ["AlertmanagerClient", "Incoming", "summary_of"]

logger = logging.getLogger(__name__)


def summary_of(annotations: Mapping[str, Any]) -> str:
    return str(annotations.get("summary") or annotations.get("description") or "")


@dataclass(frozen=True)
class Incoming:
    labels: dict[str, str]
    summary: str
    firing: bool
    started_at: datetime
    suppressed: bool = False

    @classmethod
    def read(cls, data: Mapping[str, Any], *, firing: bool) -> Incoming:
        return cls(
            labels={str(k): str(v) for k, v in data["labels"].items()},
            summary=summary_of(data.get("annotations") or {}),
            firing=firing,
            started_at=datetime.fromisoformat(data["startsAt"]),
            suppressed=isinstance(status := data.get("status"), Mapping)
            and status.get("state") == "suppressed",
        )


class AlertmanagerClient:
    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = internal_client("alertmanager", base_url, timeout=5.0, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def firing(self) -> list[Incoming]:
        found = await self._call("GET", "/api/v2/alerts", params={"active": "true"})
        return [Incoming.read(a, firing=True) for a in found]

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
            raise Unavailable(
                "ALERTMANAGER_UNREACHABLE", "告警分发（Alertmanager）暂时不可用，请稍后重试"
            ) from exc
