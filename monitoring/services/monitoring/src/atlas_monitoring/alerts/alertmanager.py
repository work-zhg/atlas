from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from atlas_base import Versions
from atlas_servicekit import internal_client

from ..errors import Unavailable
from ..i18n import t

__all__ = ["AlertmanagerClient", "Incoming", "about", "annotated", "summary_of"]

logger = logging.getLogger(__name__)


_SUFFIXES = {"en-US": "_en"}


def annotated(annotations: Mapping[str, Any], name: str, plain: str = "") -> str:
    words = plain or str(annotations.get(name) or "")
    others = {
        locale: str(annotations[name + suffix])
        for locale, suffix in _SUFFIXES.items()
        if annotations.get(name + suffix)
    }
    return Versions(words, others) if words and others else words


def summary_of(annotations: Mapping[str, Any]) -> str:
    return annotated(annotations, "summary") or annotated(annotations, "description")


def about(annotations: Mapping[str, Any]) -> str:
    return annotated(annotations, "description") or annotated(annotations, "summary")


@dataclass(frozen=True)
class Incoming:
    labels: dict[str, str]
    title: str
    summary: str
    firing: bool
    started_at: datetime
    suppressed: bool = False

    @classmethod
    def read(cls, data: Mapping[str, Any], *, firing: bool) -> Incoming:
        return cls(
            labels={str(k): str(v) for k, v in data["labels"].items()},
            title=annotated(
                data.get("annotations") or {}, "title", str(data["labels"].get("alertname", ""))
            ),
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
            raise Unavailable("ALERTMANAGER_UNREACHABLE", t("alertmanager.unavailable")) from exc
