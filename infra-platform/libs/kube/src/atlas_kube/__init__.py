from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

__all__ = ["KubeApi", "KubeError", "KubeNamespace"]

_SA = Path("/var/run/secrets/kubernetes.io/serviceaccount")


class KubeError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"K8s 接口返回 {status}：{message}" if status else message)
        self.status = status


class KubeApi:
    def __init__(
        self,
        base_url: str = "https://kubernetes.default.svc",
        *,
        token: Callable[[], str] | None = None,
        verify: str | bool = True,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._token = token
        self._http = httpx.AsyncClient(
            base_url=base_url,
            verify=verify,
            transport=transport,
            timeout=httpx.Timeout(30, connect=5),
            trust_env=False,
        )

    @classmethod
    def in_cluster(cls) -> KubeApi:
        host = os.environ.get("KUBERNETES_SERVICE_HOST")
        port = os.environ.get("KUBERNETES_SERVICE_PORT", "443")
        if not host or not (_SA / "token").exists():
            raise KubeError(0, "不在集群里（没有服务账号的令牌）")
        return cls(
            f"https://{host}:{port}",
            token=lambda: (_SA / "token").read_text().strip(),
            verify=str(_SA / "ca.crt"),
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    def namespace(self, name: str) -> KubeNamespace:
        return KubeNamespace(self, name)

    async def request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        content_type: str = "application/json",
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._token()}"} if self._token else {}
        if body is not None:
            headers["Content-Type"] = content_type
        try:
            response = await self._http.request(
                method, path, json=body, params=params, headers=headers
            )
        except httpx.HTTPError as exc:
            raise KubeError(0, f"连不上 K8s 接口：{exc}") from exc
        if response.is_error:
            raise KubeError(response.status_code, response.text[:300])
        return response

    async def get(self, path: str) -> dict[str, Any]:
        found: dict[str, Any] = (await self.request("GET", path)).json()
        return found

    async def merge_patch(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        patched: dict[str, Any] = (
            await self.request(
                "PATCH", path, body=body, content_type="application/merge-patch+json"
            )
        ).json()
        return patched


class KubeNamespace:
    def __init__(self, api: KubeApi, name: str) -> None:
        self.api = api
        self.name = name

    async def aclose(self) -> None:
        await self.api.aclose()

    async def call(
        self, method: str, path: str, *, body: dict[str, Any] | None = None, **params: str
    ) -> httpx.Response:
        return await self.api.request(
            method, f"/api/v1/namespaces/{self.name}/{path}", body=body, params=params
        )
