from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Protocol
from uuid import UUID

import httpx
from atlas_base import LOCALES, SOURCE_LOCALE, localize
from atlas_opsapi import sign
from atlas_servicekit import internal_client
from pydantic import SecretStr

from ..errors import Unavailable
from ..i18n import t

__all__ = ["ReaderConnection", "ReaderRegistry", "ReportConnections"]


@dataclass(frozen=True)
class ReaderConnection:
    name: str
    host: str
    port: int
    database: str
    account: str
    password: str

    def __repr__(self) -> str:
        return f"ReaderConnection({self.account}@{self.host}:{self.port}/{self.database})"


class ReaderRegistry(Protocol):
    async def register(self, tenant_uuid: UUID, connection: ReaderConnection) -> UUID: ...

    async def revoke(self, tenant_uuid: UUID) -> None: ...


class ReportConnections:
    def __init__(
        self,
        base_url: str,
        *,
        provider: str,
        key: SecretStr | None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = internal_client(
            "report", base_url, timeout=httpx.Timeout(30, connect=5), transport=transport
        )
        self._provider = provider
        self._key = key

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _call(self, method: str, tenant_uuid: UUID, body: bytes = b"") -> httpx.Response:
        if self._key is None:
            raise Unavailable("READER_KEY_MISSING", t("report.noKey"))
        path = f"/ops/v1/tenants/{tenant_uuid}/provided-connections/{self._provider}"
        headers = sign(self._key.get_secret_value().encode(), method, path, body)
        if body:
            headers["Content-Type"] = "application/json"
        try:
            response = await self._http.request(method, path, content=body, headers=headers)
        except httpx.HTTPError as exc:
            raise Unavailable("REPORT_UNREACHABLE", t("report.unreachable", exc=exc)) from exc
        if response.is_error:
            raise Unavailable(
                "REPORT_REFUSED",
                t("report.refused", status=response.status_code, response=response.text[:300]),
            )
        return response

    async def register(self, tenant_uuid: UUID, connection: ReaderConnection) -> UUID:
        name = connection.name
        body = json.dumps(
            {
                "kind": "starrocks",
                **asdict(connection),
                "translations": {
                    locale: {"name": localize(name, locale)}
                    for locale in LOCALES
                    if locale != SOURCE_LOCALE
                },
            },
            ensure_ascii=False,
        ).encode()
        response = await self._call("PUT", tenant_uuid, body)
        return UUID(response.json()["uuid"])

    async def revoke(self, tenant_uuid: UUID) -> None:
        await self._call("DELETE", tenant_uuid)
