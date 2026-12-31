from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode, urlparse
from uuid import UUID

import httpx
from atlas_servicekit import internal_client

from ..i18n import t
from ..settings import Settings

__all__ = [
    "DeviceGateway",
    "DeviceStatus",
    "FileResponse",
    "GatewayUnavailable",
    "SessionGrant",
    "Upstream",
]

logger = logging.getLogger(__name__)

_PRESENCE_BATCH = 500


class GatewayUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class DeviceStatus:
    device_uuid: str
    instance: str
    name: str = ""
    owner: str = ""
    report: dict[str, Any] = field(default_factory=dict)

    @property
    def clis(self) -> dict[str, str]:
        clis = self.report.get("clis")
        return clis if isinstance(clis, dict) else {}

    @property
    def allowed_roots(self) -> list[str]:
        policy = self.report.get("policy")
        roots = policy.get("allowed_roots") if isinstance(policy, dict) else None
        return [str(r) for r in roots] if isinstance(roots, list) else []

    @property
    def remote_files(self) -> bool:
        policy = self.report.get("policy")
        return bool(policy.get("remote_files", True)) if isinstance(policy, dict) else True

    @property
    def browser(self) -> dict[str, Any]:
        browser = self.report.get("browser")
        return browser if isinstance(browser, dict) else {}


@dataclass(frozen=True)
class Upstream:
    id: str
    kind: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class SessionGrant:
    token: str
    endpoints: dict[str, str]


@dataclass
class FileResponse:
    status: int
    headers: dict[str, str]
    body: Any = None
    stream: AsyncIterator[bytes] | None = None
    _response: httpx.Response | None = None

    async def aclose(self) -> None:
        if self._response is not None:
            await self._response.aclose()


class DeviceGateway:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base = (settings.device_gateway_url or "").rstrip("/")
        token = settings.device_gateway_token
        self._token = token.get_secret_value() if token is not None else ""
        self._timeout = settings.device_gateway_timeout_s
        self._transport = transport

    @property
    def configured(self) -> bool:
        return bool(self._base)

    async def presence(self, device_uuid: str) -> DeviceStatus | None:
        return (await self.presence_of([device_uuid])).get(device_uuid)

    async def online(self, device_uuid: UUID) -> bool:
        return self.configured and await self.presence(str(device_uuid)) is not None

    async def presence_of(self, device_uuids: Sequence[str]) -> dict[str, DeviceStatus]:
        wanted = list(dict.fromkeys(device_uuids))
        out: dict[str, DeviceStatus] = {}
        for i in range(0, len(wanted), _PRESENCE_BATCH):
            resp = await self._request(
                "POST",
                f"{self._base}/internal/presence",
                json={"devices": wanted[i : i + _PRESENCE_BATCH]},
            )
            for body in _json(resp).get("data") or []:
                status = DeviceStatus(
                    device_uuid=str(body["device"]),
                    instance=str(body.get("instance") or self._base),
                    name=str(body.get("name") or ""),
                    owner=str(body.get("owner") or ""),
                    report=body.get("report") if isinstance(body.get("report"), dict) else {},
                )
                out[status.device_uuid] = status
        return out

    async def register(
        self,
        thread_uuid: str,
        *,
        device_uuid: str,
        owner_uuid: str,
        launch: dict[str, Any],
        upstreams: list[Upstream],
    ) -> SessionGrant:
        body = {
            "device": device_uuid,
            "owner": owner_uuid,
            "launch": launch,
            "upstreams": [
                {"id": u.id, "kind": u.kind, "url": u.url, "headers": u.headers} for u in upstreams
            ],
        }
        resp = await self._request(
            "PUT", f"{self._base}/internal/sessions/{thread_uuid}", json=body
        )
        data = _json(resp)
        return SessionGrant(token=str(data["token"]), endpoints=dict(data.get("endpoints") or {}))

    def host_url(self, status: DeviceStatus, thread_uuid: str) -> tuple[str, str]:
        parsed = urlparse(status.instance)
        scheme = "wss" if parsed.scheme == "https" else "ws"
        url = f"{scheme}://{parsed.netloc}{parsed.path.rstrip('/')}/internal/host/{thread_uuid}"
        return url, self._token

    async def revoke(self, thread_uuid: str) -> None:
        resp = await self._request("DELETE", f"{self._base}/internal/sessions/{thread_uuid}")
        if resp.status_code not in (200, 204, 404):
            raise GatewayUnavailable(t("device.revokeFailed", status_code=resp.status_code))

    async def disconnect(self, device_uuid: str) -> None:
        status = await self.presence(device_uuid)
        base = status.instance.rstrip("/") if status is not None else self._base
        await self._request("POST", f"{base}/internal/devices/{device_uuid}/disconnect", json={})

    async def files(self, status: DeviceStatus, op: str, **params: Any) -> FileResponse:
        body = {"op": op, **{k: v for k, v in params.items() if v is not None}}
        url = f"{status.instance.rstrip('/')}/internal/files/{status.device_uuid}"
        client = self._client(timeout=httpx.Timeout(self._timeout, read=None))
        try:
            request = client.build_request("POST", url, json=body, headers=self._headers())
            resp = await client.send(request, stream=True)
        except httpx.HTTPError as exc:
            await client.aclose()
            raise GatewayUnavailable(t("device.gatewayUnreachable", exc=exc)) from exc
        headers = dict(resp.headers)
        if op == "fetch" and resp.status_code in (200, 206):

            async def stream() -> AsyncIterator[bytes]:
                try:
                    async for chunk in resp.aiter_raw():
                        yield chunk
                finally:
                    await resp.aclose()
                    await client.aclose()

            return FileResponse(resp.status_code, headers, stream=stream(), _response=resp)
        try:
            raw = await resp.aread()
        finally:
            await resp.aclose()
            await client.aclose()
        return FileResponse(resp.status_code, headers, body=_decode(raw))

    async def browser(self, status: DeviceStatus, body: dict[str, Any]) -> tuple[int, Any]:
        url = f"{status.instance.rstrip('/')}/internal/browser/{status.device_uuid}"
        try:
            async with self._client(timeout=httpx.Timeout(self._timeout, read=150.0)) as client:
                resp = await client.post(url, json=body, headers=self._headers())
        except httpx.HTTPError as exc:
            raise GatewayUnavailable(t("device.gatewayUnreachable", exc=exc)) from exc
        return resp.status_code, _decode(resp.content)

    def view_url(self, status: DeviceStatus, thread_uuid: str, screen: str) -> tuple[str, str]:
        parsed = urlparse(status.instance)
        scheme = "wss" if parsed.scheme == "https" else "ws"
        query = urlencode({"thread": thread_uuid, "screen": screen})
        base = f"{scheme}://{parsed.netloc}{parsed.path.rstrip('/')}"
        return f"{base}/internal/view/{status.device_uuid}?{query}", self._token

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"} if self._token else {}

    def _client(self, *, timeout: float | httpx.Timeout | None = None) -> httpx.AsyncClient:
        return internal_client(
            "devicegw",
            timeout=timeout if timeout is not None else self._timeout,
            transport=self._transport,
        )

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if not self._base:
            raise GatewayUnavailable(t("device.noGateway"))
        try:
            async with self._client() as client:
                resp = await client.request(method, url, headers=self._headers(), **kwargs)
        except httpx.HTTPError as exc:
            raise GatewayUnavailable(t("device.gatewayUnreachable", exc=exc)) from exc
        if resp.status_code >= 500:
            raise GatewayUnavailable(
                t("device.gatewayStatus", status_code=resp.status_code, resp=resp.text[:200])
            )
        return resp


def _json(resp: httpx.Response) -> dict[str, Any]:
    if resp.status_code >= 400:
        raise GatewayUnavailable(
            t("device.gatewayStatus", status_code=resp.status_code, resp=resp.text[:200])
        )
    data = resp.json()
    return data if isinstance(data, dict) else {}


def message_of(body: Any) -> str:
    said = body.get("message") if isinstance(body, dict) else None
    return str(said or t("device.noAnswer"))


def _decode(raw: bytes) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return raw.decode(errors="replace")
