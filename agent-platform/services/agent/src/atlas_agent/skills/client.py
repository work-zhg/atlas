from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
from atlas_servicekit import internal_client

from ..errors import CapabilityUnavailable
from ..i18n import t
from ..outbound import outbound_headers

__all__ = ["SkillClient", "SkillServiceUnavailable"]

_TIMEOUT = httpx.Timeout(5.0, connect=2.0)


class SkillServiceUnavailable(CapabilityUnavailable):
    system_fault = True


def _headers() -> dict[str, str]:
    return {k: v for k, v in outbound_headers().items() if k in ("X-Tenant-Id", "X-Caller-App")}


class SkillClient:
    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base = base_url.rstrip("/")
        self._transport = transport

    async def get(self, path: str) -> Any:
        return await self._request("GET", path)

    async def post(self, path: str, body: Any) -> Any:
        return await self._request("POST", path, json=body)

    async def read_as(self, who: UUID, path: str) -> Any | None:
        return await self._request("GET", path, who=who, missing_ok=True)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        who: UUID | None = None,
        missing_ok: bool = False,
        **kw: Any,
    ) -> Any:
        headers = _headers() if who is None else {**_headers(), "X-Uid": str(who)}
        try:
            async with internal_client(
                "skill", timeout=_TIMEOUT, transport=self._transport
            ) as client:
                resp = await client.request(method, f"{self._base}{path}", headers=headers, **kw)
        except httpx.HTTPError as exc:
            raise SkillServiceUnavailable(t("skill.unavailable", name=type(exc).__name__)) from exc
        if resp.status_code == 404 and missing_ok:
            return None
        if resp.status_code >= 400:
            raise SkillServiceUnavailable(
                t("skill.status", status_code=resp.status_code, resp=resp.text[:200])
            )
        return resp.json()
