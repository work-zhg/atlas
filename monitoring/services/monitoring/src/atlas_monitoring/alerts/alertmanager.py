"""和 Alertmanager 打交道：读它转来的、问它现在有哪些、在它上面静默。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from atlas_servicekit import internal_client

from ..errors import Unavailable

__all__ = ["AlertmanagerClient", "Incoming", "summary_of"]


def summary_of(annotations: Mapping[str, Any]) -> str:
    return str(annotations.get("summary") or annotations.get("description") or "")


@dataclass(frozen=True)
class Incoming:
    """它说的一条告警，不管是转来的还是问来的。"""

    labels: dict[str, str]
    summary: str
    firing: bool
    started_at: datetime

    @classmethod
    def read(cls, data: Mapping[str, Any], *, firing: bool) -> Incoming:
        return cls(
            labels={str(k): str(v) for k, v in data["labels"].items()},
            summary=summary_of(data.get("annotations") or {}),
            firing=firing,
            started_at=datetime.fromisoformat(data["startsAt"]),
        )


class AlertmanagerClient:
    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = internal_client("alertmanager", base_url, timeout=5.0, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def firing(self) -> list[Incoming]:
        """现在在响的全部，静默、抑制着的也算。"""
        found = await self._call("GET", "/api/v2/alerts", params={"active": "true"})
        return [Incoming.read(a, firing=True) for a in found]

    async def silence(
        self, labels: Mapping[str, str], *, start: datetime, end: datetime, who: str, reason: str
    ) -> str:
        """只静默标签一模一样的这一条，返回编号。"""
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
            raise Unavailable(
                "ALERTMANAGER_UNREACHABLE", f"Alertmanager 连不上（{type(exc).__name__}）"
            ) from exc
