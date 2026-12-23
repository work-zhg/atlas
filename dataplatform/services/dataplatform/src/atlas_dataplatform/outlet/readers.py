"""ReaderRegistry：告诉读者「这个企业的只读连接是这个」。现在只有报表平台一个读者，以后有别的加一个实现。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Protocol
from uuid import UUID

import httpx
from atlas_opsapi import sign
from atlas_servicekit import internal_client
from pydantic import SecretStr

from ..errors import Unavailable

__all__ = ["ReaderConnection", "ReaderRegistry", "ReportConnections"]


@dataclass(frozen=True)
class ReaderConnection:
    #: 企业在报表平台里看到的连接名
    name: str
    host: str
    port: int
    database: str
    account: str
    password: str

    def __repr__(self) -> str:
        return f"ReaderConnection({self.account}@{self.host}:{self.port}/{self.database})"


class ReaderRegistry(Protocol):
    async def register(self, tenant_uuid: UUID, connection: ReaderConnection) -> UUID:
        """同一个企业重复登记是覆盖，不会多出一条。返回读者那边的连接编号。"""

    async def revoke(self, tenant_uuid: UUID) -> None:
        """没登记过也算成功。"""


class ReportConnections:
    """报表平台的「登记连接」接口。用单独的一把密钥签名，它只能登记和撤销，做不了别的。"""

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
            raise Unavailable("READER_KEY_MISSING", "没有配置往报表平台登记连接的密钥")
        path = f"/ops/v1/tenants/{tenant_uuid}/provided-connections/{self._provider}"
        headers = sign(self._key.get_secret_value().encode(), method, path, body)
        if body:
            headers["Content-Type"] = "application/json"
        try:
            response = await self._http.request(method, path, content=body, headers=headers)
        except httpx.HTTPError as exc:
            raise Unavailable("REPORT_UNREACHABLE", f"报表平台连不上：{exc}") from exc
        if response.is_error:
            # ★ 不带请求内容：里面有密码
            raise Unavailable(
                "REPORT_REFUSED",
                f"报表平台没有接受（{response.status_code}）：{response.text[:300]}",
            )
        return response

    async def register(self, tenant_uuid: UUID, connection: ReaderConnection) -> UUID:
        body = json.dumps({"kind": "starrocks", **asdict(connection)}, ensure_ascii=False).encode()
        response = await self._call("PUT", tenant_uuid, body)
        return UUID(response.json()["uuid"])

    async def revoke(self, tenant_uuid: UUID) -> None:
        await self._call("DELETE", tenant_uuid)
