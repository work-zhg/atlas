from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx
from atlas_servicekit import internal_client
from atlas_tenancy import TENANT_HEADER

from ..i18n import t

__all__ = ["SystemClient"]


class SystemClient:
    def __init__(
        self,
        *,
        caller: str,
        timeout_s: Callable[[], float],
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = internal_client("system", transport=transport)
        self._caller = caller
        self._timeout_s = timeout_s

    async def aclose(self) -> None:
        await self._http.aclose()

    async def post(
        self, url: str, tenant: UUID, uid: str | None, body: dict[str, Any]
    ) -> str | None:
        headers = {"X-Caller-App": self._caller, TENANT_HEADER: str(tenant)}
        if uid:
            headers["X-Uid"] = uid
        try:
            r = await self._http.post(url, json=body, headers=headers, timeout=self._timeout_s())
        except httpx.HTTPError as exc:
            return t("system.noAnswer", name=type(exc).__name__)
        return None if r.is_success else t("system.status", status=r.status_code)
