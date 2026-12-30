from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any, Protocol
from uuid import UUID

import httpx
from atlas_base import LOCALES, SOURCE_LOCALE, localize
from atlas_opsapi import sign
from atlas_servicekit import internal_client
from pydantic import SecretStr

from ..errors import Unavailable
from ..i18n import t

__all__ = [
    "AlertRegistry",
    "MonitoringSources",
    "ReaderConnection",
    "ReaderRegistry",
    "ReportConnections",
]

TIMEOUT = httpx.Timeout(30, connect=5)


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


class AlertRegistry(Protocol):
    @property
    def installed(self) -> bool: ...

    async def publish(self, catalog: dict[str, Any]) -> None: ...

    async def register(self, tenant_uuid: UUID, connection: ReaderConnection) -> None: ...

    async def revoke(self, tenant_uuid: UUID) -> None: ...


async def _signed(
    http: httpx.AsyncClient, key: SecretStr, method: str, path: str, content: Any
) -> httpx.Response:
    body = b"" if content is None else json.dumps(content, ensure_ascii=False).encode()
    headers = sign(key.get_secret_value().encode(), method, path, body)
    if body:
        headers["Content-Type"] = "application/json"
    return await http.request(method, path, content=body, headers=headers)


class ReportConnections:
    def __init__(
        self,
        base_url: str,
        *,
        provider: str,
        key: SecretStr | None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = internal_client("report", base_url, timeout=TIMEOUT, transport=transport)
        self._provider = provider
        self._key = key

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _call(self, method: str, tenant_uuid: UUID, content: Any = None) -> httpx.Response:
        if self._key is None:
            raise Unavailable("READER_KEY_MISSING", t("report.noKey"))
        path = f"/ops/v1/tenants/{tenant_uuid}/provided-connections/{self._provider}"
        try:
            response = await _signed(self._http, self._key, method, path, content)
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
        content = {
            "kind": "starrocks",
            **asdict(connection),
            "translations": {
                locale: {"name": localize(name, locale)}
                for locale in LOCALES
                if locale != SOURCE_LOCALE
            },
        }
        response = await self._call("PUT", tenant_uuid, content)
        return UUID(response.json()["uuid"])

    async def revoke(self, tenant_uuid: UUID) -> None:
        await self._call("DELETE", tenant_uuid)


class MonitoringSources:
    def __init__(
        self,
        base_url: str,
        *,
        provider: str,
        key: SecretStr | None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.installed = bool(base_url)
        self._http = internal_client("monitoring", base_url, timeout=TIMEOUT, transport=transport)
        self._provider = provider
        self._key = key

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _call(self, method: str, path: str, content: Any = None) -> None:
        if self._key is None:
            raise Unavailable("ALERT_KEY_MISSING", t("monitoring.noKey"))
        try:
            response = await _signed(self._http, self._key, method, path, content)
        except httpx.HTTPError as exc:
            raise Unavailable(
                "MONITORING_UNREACHABLE", t("monitoring.unreachable", exc=exc)
            ) from exc
        if response.is_error:
            raise Unavailable(
                "MONITORING_REFUSED",
                t("monitoring.refused", status=response.status_code, response=response.text[:300]),
            )

    def _source(self, tenant_uuid: UUID) -> str:
        return f"/ops/v1/tenants/{tenant_uuid}/alert-sources/{self._provider}"

    async def publish(self, catalog: dict[str, Any]) -> None:
        await self._call("PUT", f"/ops/v1/alert-catalogs/{self._provider}", catalog)

    async def register(self, tenant_uuid: UUID, connection: ReaderConnection) -> None:
        content = asdict(connection)
        del content["name"]
        await self._call("PUT", self._source(tenant_uuid), content)

    async def revoke(self, tenant_uuid: UUID) -> None:
        await self._call("DELETE", self._source(tenant_uuid))
