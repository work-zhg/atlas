from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any, TypedDict
from uuid import UUID

import httpx
from atlas_servicekit import ErrorBody, internal_client

from .errors import Conflict, Forbidden, Invalid, NotFound, TFError, Upstream
from .i18n import t
from .outbound import outbound_headers

__all__ = ["AgentPlatform", "RunBusy"]

AGENT_BATCH_MAX = 200
USER_BATCH_MAX = 500
SPACE_BATCH_MAX = 20


def _batches[T](items: Sequence[T], size: int) -> Iterator[list[T]]:
    for i in range(0, len(items), size):
        yield list(items[i : i + size])


class RunBusy(Conflict):
    def __init__(self) -> None:
        super().__init__("AGENT_BUSY", t("agent.busy"))


def _error(r: httpx.Response) -> TFError:
    message = ErrorBody.read(r).message
    if r.status_code == 404:
        return NotFound("ATLAS_NOT_FOUND", message)
    if r.status_code == 403:
        return Forbidden("ATLAS_FORBIDDEN", message)
    if r.status_code in (400, 422):
        return Invalid("ATLAS_INVALID", message)
    if r.status_code == 409:
        return Conflict("ATLAS_CONFLICT", message)
    return Upstream("ATLAS_ERROR", t("agent.returned", status=r.status_code, message=message[:200]))


class UploadedOut(TypedDict):
    path: str
    size: int


class AgentPlatform:
    def __init__(self, base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._http = internal_client("agent", base_url, timeout=15.0, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _send(self, method: str, path: str, **kw: Any) -> httpx.Response:
        headers = {**outbound_headers(), **(kw.pop("headers", None) or {})}
        try:
            return await self._http.request(method, path, headers=headers, **kw)
        except httpx.HTTPError as exc:
            raise Upstream("ATLAS_UNAVAILABLE", t("agent.unavailable")) from exc

    async def _call(self, method: str, path: str, **kw: Any) -> Any:
        r = await self._send(method, path, **kw)
        if r.status_code >= 400:
            raise _error(r)
        return r.json() if r.content else None

    async def list_agents(self, q: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": 200, "status": "enabled"}
        if q:
            params["q"] = q
        return list((await self._call("GET", "/v1/agents", params=params))["data"])

    async def agents_by_id(self, agent_ids: Sequence[str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for part in _batches(agent_ids, AGENT_BATCH_MAX):
            out.extend((await self._call("POST", "/v1/agents/batch", json={"ids": part}))["data"])
        return out

    async def share_use(self, agent_ids: Sequence[str], uids: Sequence[UUID]) -> None:
        for agents in _batches(agent_ids, AGENT_BATCH_MAX):
            for people in _batches([str(u) for u in uids], USER_BATCH_MAX):
                body = {"agent_ids": agents, "user_ids": people}
                await self._call("POST", "/v1/agents/share-use", json=body)

    async def open_workspace(self, space_uuid: UUID, title: str) -> dict[str, Any]:
        return dict(
            await self._call(
                "POST",
                "/v1/app-workspaces",
                json={"space_uuid": str(space_uuid), "title": title[:100]},
            )
        )

    async def release_workspaces(self, space_uuids: Sequence[UUID]) -> None:
        for part in _batches([str(u) for u in space_uuids], SPACE_BATCH_MAX):
            await self._call("POST", "/v1/app-workspaces/release", json={"space_uuids": part})

    async def list_files(self, space_uuid: UUID, dir: str) -> dict[str, Any]:
        return dict(
            await self._call("GET", f"/v1/app-workspaces/{space_uuid}/files", params={"dir": dir})
        )

    async def stat_files(self, space_uuid: UUID, paths: list[str]) -> list[str]:
        r = await self._call(
            "POST", f"/v1/app-workspaces/{space_uuid}/files/stat", json={"paths": paths}
        )
        return list(r["missing"])

    async def put_file(self, space_uuid: UUID, path: str, data: bytes) -> UploadedOut:
        r = await self._call(
            "PUT",
            f"/v1/app-workspaces/{space_uuid}/files",
            params={"path": path},
            content=data,
            headers={"Content-Type": "application/octet-stream"},
        )
        return {"path": r["path"], "size": r["size"]}

    async def download(self, space_uuid: UUID, path: str) -> tuple[int, AsyncIterator[bytes]]:
        req = self._http.build_request(
            "GET",
            f"/v1/app-workspaces/{space_uuid}/files/download",
            params={"path": path},
            headers=outbound_headers(),
        )
        try:
            r = await self._http.send(req, stream=True)
        except httpx.HTTPError as exc:
            raise Upstream("ATLAS_UNAVAILABLE", t("agent.unavailable")) from exc
        if r.status_code >= 400:
            await r.aread()
            await r.aclose()
            raise _error(r)

        async def body() -> AsyncIterator[bytes]:
            try:
                async for chunk in r.aiter_raw():
                    yield chunk
            finally:
                await r.aclose()

        return int(r.headers.get("content-length") or 0), body()

    async def create_thread(
        self, agent_id: str, *, title: str, app_workspace: UUID, platform_services: Sequence[str]
    ) -> str:
        r = await self._call(
            "POST",
            "/v1/threads",
            json={
                "agent_id": agent_id,
                "title": title[:256],
                "app_workspace": str(app_workspace),
                "platform_services": list(platform_services),
            },
        )
        return str(r["id"])

    async def create_run(
        self, thread_id: str, content: list[dict[str, Any]], *, idempotency_key: str
    ) -> str:
        r = await self._send(
            "POST",
            f"/v1/threads/{thread_id}/runs",
            json={"content": content},
            headers={"Idempotency-Key": idempotency_key},
        )
        if r.status_code == 409:
            raise RunBusy()
        if r.status_code >= 400:
            raise _error(r)
        return str(r.json()["run_id"])

    async def cancel_run(self, run_id: str) -> None:
        r = await self._send("POST", f"/v1/runs/{run_id}/cancel")
        if r.status_code >= 400 and r.status_code not in (404, 409):
            raise _error(r)
