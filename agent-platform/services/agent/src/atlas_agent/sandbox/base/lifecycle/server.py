from __future__ import annotations

import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from pydantic import SecretStr

from ..network.policy import policy_json
from .spec import CreateSpec
from .state import SandboxState

__all__ = [
    "API_KEY_HEADER",
    "EXECD_TOKEN_ENV",
    "Endpoint",
    "LifecycleError",
    "LifecycleServer",
    "RemoteSandbox",
]

API_KEY_HEADER = "OPEN-SANDBOX-API-KEY"
EXECD_TOKEN_ENV = "EXECD_ACCESS_TOKEN"


class LifecycleError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Endpoint:
    url: str
    headers: Mapping[str, str]


@dataclass(frozen=True)
class RemoteSandbox:
    external_id: str
    state: SandboxState
    labels: Mapping[str, str]
    created_at: datetime | None
    message: str = ""


class LifecycleServer:
    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: SecretStr,
        *,
        timeout_s: float = 200.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = name
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._timeout = timeout_s
        self._transport = transport

    @property
    def base_url(self) -> str:
        return self._base

    async def create(
        self, spec: CreateSpec, *, access_token: SecretStr, service_token: SecretStr | None
    ) -> RemoteSandbox:
        body = await self._json(
            "POST", "/sandboxes", json=request_body(spec, access_token, service_token)
        )
        return _remote(body)

    async def get(self, external_id: str) -> RemoteSandbox | None:
        try:
            return _remote(await self._json("GET", f"/sandboxes/{external_id}"))
        except LifecycleError as exc:
            if exc.status == 404:
                return None
            raise

    async def list(self, labels: Mapping[str, str]) -> list[RemoteSandbox]:
        query = urllib.parse.quote(urllib.parse.urlencode(dict(labels)))
        items: list[RemoteSandbox] = []
        page = 1
        while True:
            body = await self._json("GET", f"/sandboxes?metadata={query}&page={page}&pageSize=100")
            items.extend(_remote(sb) for sb in body.get("items", []))
            if not (body.get("pagination") or {}).get("hasNextPage"):
                return items
            page += 1

    async def delete(self, external_id: str) -> None:
        try:
            await self._call("DELETE", f"/sandboxes/{external_id}")
        except LifecycleError as exc:
            if exc.status != 404:
                raise

    async def endpoint(self, external_id: str, port: int) -> Endpoint:
        body = await self._json("GET", f"/sandboxes/{external_id}/endpoints/{port}")
        address = str(body["endpoint"])
        url = address if "://" in address else f"http://{address}"
        return Endpoint(url, {str(k): str(v) for k, v in (body.get("headers") or {}).items()})

    async def _json(self, method: str, path: str, **kw: Any) -> dict[str, Any]:
        return (await self._call(method, path, **kw)).json()

    async def _call(self, method: str, path: str, **kw: Any) -> httpx.Response:
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport, trust_env=False
            ) as client:
                resp = await client.request(
                    method,
                    f"{self._base}/v1{path}",
                    headers={API_KEY_HEADER: self._key.get_secret_value()},
                    **kw,
                )
        except httpx.HTTPError as exc:
            raise LifecycleError(f"OpenSandbox 不可达（{self.name}：{self._base}）：{exc}") from exc
        if resp.status_code >= 400:
            raise LifecycleError(
                f"OpenSandbox 返回 {resp.status_code}：{_detail(resp)}", status=resp.status_code
            )
        return resp


def request_body(
    spec: CreateSpec, access_token: SecretStr, service_token: SecretStr | None
) -> dict[str, Any]:
    env = dict(spec.env)
    env.update({k: v.get_secret_value() for k, v in spec.secret_env.items()})
    env[EXECD_TOKEN_ENV] = access_token.get_secret_value()
    if spec.service_token_env:
        if service_token is None:
            raise ValueError("声明了 service_token_env 却没有服务令牌")
        env[spec.service_token_env] = service_token.get_secret_value()
    r = spec.resources
    limits = {"cpu": r.cpu_limit, "memory": r.memory_limit}
    requests = {"cpu": r.cpu_request, "memory": r.memory_request}
    if r.ephemeral_storage_limit:
        limits["ephemeral-storage"] = r.ephemeral_storage_limit
        requests["ephemeral-storage"] = "0"
    return {
        "image": {"uri": spec.image},
        "entrypoint": list(spec.entrypoint),
        "timeout": None,
        "resourceLimits": limits,
        "resourceRequests": requests,
        "env": env,
        "metadata": spec.labels.as_dict(),
        "volumes": [
            {
                "name": v.name,
                "pvc": {"claimName": v.claim, "createIfNotExists": False},
                "mountPath": v.mount_path,
                "subPath": v.sub_path,
                "readOnly": v.read_only,
            }
            for v in spec.volumes
        ],
        **policy_json(spec.network),
    }


def _remote(body: dict[str, Any]) -> RemoteSandbox:
    status = body.get("status") or {}
    return RemoteSandbox(
        external_id=str(body["id"]),
        state=SandboxState.parse(status.get("state")),
        labels={str(k): str(v) for k, v in (body.get("metadata") or {}).items()},
        created_at=_parse_time(body.get("createdAt")),
        message=str(status.get("message") or ""),
    )


def _parse_time(raw: object) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None


def _detail(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:300]
    if isinstance(body, dict):
        return str(body.get("message") or body.get("detail") or body)[:300]
    return str(body)[:300]
