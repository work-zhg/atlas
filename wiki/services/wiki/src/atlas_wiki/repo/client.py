from __future__ import annotations

import base64
import logging
from collections.abc import AsyncIterator, Collection, Mapping
from contextlib import asynccontextmanager
from datetime import datetime
from itertools import batched
from typing import Any
from urllib.parse import quote
from uuid import UUID

import httpx
from atlas_servicekit import internal_client
from atlas_tenancy import tenant_headers
from atlas_ucclient import Level

from ..access import PushRule
from ..i18n import t
from .model import (
    Author,
    Change,
    ChangeKind,
    Commit,
    CommitRequest,
    FileStream,
    HeadResult,
    Log,
    RepoChoice,
    RepoChoices,
    RepoFault,
    RepoInfo,
    RepoMember,
    RepoPlan,
    RepoRef,
    SetResult,
    TreeEntry,
    repo_error,
)

__all__ = ["CoderepoClient"]

logger = logging.getLogger(__name__)

_HEADS_BATCH = 100
_MEMBERS_BATCH = 50

_FAULTS = {
    "COMMIT_NOT_FOUND": RepoFault.NOT_FOUND,
    "FILE_NOT_FOUND": RepoFault.NOT_FOUND,
    "FILE_STALE": RepoFault.STALE,
    "INSTANCE_NOT_FOUND": RepoFault.MISSING,
    "NOT_FOUND_ON_INSTANCE": RepoFault.MISSING,
    "NOT_REPO_OWNER": RepoFault.NOT_OWNER,
    "REPO_NOT_FOUND": RepoFault.MISSING,
    "REPO_TOO_LARGE": RepoFault.TOO_LARGE,
    "REPO_USED": RepoFault.USED,
}
_MEMBER_REASONS = {
    "no_account": t("member.noAccount"),
    "failed": t("member.gitRefused"),
}


def _fault(code: str, status: int) -> RepoFault:
    return _FAULTS.get(code, RepoFault.UNREACHABLE if status >= 500 else RepoFault.REJECTED)


def _info(body: dict[str, Any]) -> RepoInfo:
    return RepoInfo(
        path=body["path"],
        default_branch=body["default_branch"],
        clone_url=body["clone_url"],
        ssh_url=body["ssh_url"],
        web_url=body["web_url"],
        open_to_all=body["open_to_all"],
        rules_url=body["rules_url"],
    )


def _member(m: dict[str, Any]) -> RepoMember:
    return RepoMember(
        UUID(m["uid"]) if m["uid"] else None,
        m["username"],
        Level.of(m["level"]),
        m["role"],
        m["inherited"],
    )


def _used_by(key: str | None) -> UUID | None:
    return UUID(key) if key else None


def _set(r: dict[str, Any]) -> SetResult:
    done = r["outcome"] == "done"
    reason = None if done else r["reason"] or _MEMBER_REASONS.get(r["outcome"])
    return SetResult(UUID(r["uid"]), done, reason, r["outcome"] == "no_account")


class CoderepoClient:
    def __init__(
        self,
        base_url: str,
        *,
        caller: str,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._http = internal_client("coderepo", base_url, timeout=timeout, transport=transport)
        self._caller = caller

    async def aclose(self) -> None:
        await self._http.aclose()

    def _headers(self) -> dict[str, str]:
        return {"X-Caller-App": self._caller, **tenant_headers()}

    @staticmethod
    def _raise(r: httpx.Response, body: Any) -> None:
        said = body if isinstance(body, dict) else {}
        code, message = str(said.get("code") or ""), str(said.get("message") or "")
        logger.warning("代码仓库没有接受 %s：%s %s %s", r.request.url, r.status_code, code, message)
        raise repo_error(_fault(code, r.status_code), message)

    async def _call(self, method: str, path: str, **kw: Any) -> Any:
        url = f"/internal/v1/repos{path}"
        try:
            r = await self._http.request(method, url, headers=self._headers(), **kw)
        except httpx.HTTPError as exc:
            logger.warning("代码仓库服务连不上：%s %s：%r", method, path, exc)
            raise repo_error(RepoFault.UNREACHABLE) from exc
        if r.status_code >= 400:
            self._raise(r, _json(r))
        return r.json() if r.content else None

    async def create(self, project: UUID, name: str, description: str) -> RepoInfo:
        body = {"key": str(project), "name": name, "description": description[:500]}
        return _info(await self._call("POST", "", json=body))

    async def choices(self, uid: str, q: str, page: int) -> RepoChoices:
        body = await self._call("GET", "/choices", params={"uid": uid, "q": q, "page": page})
        return RepoChoices(
            [
                RepoChoice(
                    ref=RepoRef(UUID(c["instance_id"]), c["remote_id"]),
                    instance_name=c["instance_name"],
                    path=c["path"],
                    name=c["name"],
                    description=c["description"],
                    open_to_all=c["open_to_all"],
                    used=c["used_by_key"] is not None,
                    used_by=_used_by(c["used_by_key"]),
                )
                for c in body["items"]
            ],
            body["has_more"],
            body["notices"],
        )

    async def plan(self, uid: str, ref: RepoRef) -> RepoPlan:
        params = {"uid": uid, "instance_id": str(ref.instance_id), "remote_id": ref.remote_id}
        body = await self._call("GET", "/plan", params=params)
        return RepoPlan(
            path=body["path"],
            name=body["name"],
            open_to_all=body["open_to_all"],
            push_rule=PushRule(body["push_rule"]),
            too_many_files=body["too_many_files"],
            used=body["used_by_key"] is not None,
            members=[_member(m) for m in body["members"]],
        )

    async def adopt(self, project: UUID, uid: str, ref: RepoRef) -> RepoInfo:
        body = {
            "key": str(project),
            "uid": uid,
            "instance_id": str(ref.instance_id),
            "remote_id": ref.remote_id,
        }
        return _info(await self._call("POST", "/adopt", json=body))

    async def info(self, project: UUID) -> RepoInfo:
        return _info(await self._call("GET", f"/{project}"))

    async def push_rule(self, project: UUID) -> PushRule:
        return PushRule((await self._call("GET", f"/{project}/push-rule"))["push_rule"])

    async def forget(self, project: UUID) -> None:
        await self._call("DELETE", f"/{project}")

    async def heads(self, projects: Collection[UUID]) -> dict[UUID, HeadResult]:
        out: dict[UUID, HeadResult] = {}
        # 逐个：接口一次最多问 100 个仓库，一批一批问
        for some in batched(dict.fromkeys(projects), _HEADS_BATCH, strict=False):
            rows = await self._call("POST", "/heads", json={"keys": [str(p) for p in some]})
            for row in rows:
                fault = _fault(row["error"], 503) if row["error"] else None
                out[UUID(row["key"])] = HeadResult(row["commit"], fault)
        return out

    async def tree(self, project: UUID, commit: str) -> list[TreeEntry]:
        rows = await self._call("GET", f"/{project}/tree", params={"commit": commit})
        return [TreeEntry(r["path"], r["blob_id"], r["size"]) for r in rows]

    @asynccontextmanager
    async def read(self, project: UUID, commit: str, path: str) -> AsyncIterator[FileStream]:
        request = self._http.build_request(
            "GET",
            f"/internal/v1/repos/{project}/file",
            params={"commit": commit, "path": path},
            headers=self._headers(),
        )
        try:
            r = await self._http.send(request, stream=True)
        except httpx.HTTPError as exc:
            logger.warning("代码仓库服务连不上：读文件：%r", exc)
            raise repo_error(RepoFault.UNREACHABLE) from exc
        try:
            if r.status_code >= 400:
                await r.aread()
                self._raise(r, _json(r))
            size = r.headers.get("content-length")
            yield FileStream(int(size) if size else None, _chunks(r))
        finally:
            await r.aclose()

    async def changes(self, project: UUID, old: str, new: str) -> list[Change]:
        rows = await self._call("GET", f"/{project}/changes", params={"old": old, "new": new})
        return [
            Change(ChangeKind(r["kind"]), r["path"], r["blob_id"], r["old_path"], r["old_blob_id"])
            for r in rows
        ]

    async def log(
        self, project: UUID, start: str, *, path: str | None = None, page: int = 1
    ) -> Log:
        params: dict[str, Any] = {"start": start, "page": page}
        if path is not None:
            params["path"] = path
        body = await self._call("GET", f"/{project}/commits", params=params)
        return Log(
            [
                Commit(
                    commit_id=c["commit"],
                    parents=c["parents"],
                    author=Author(c["author_name"], c["author_email"]),
                    at=datetime.fromisoformat(c["at"]),
                    message=c["message"],
                    request_id=c["request_id"],
                )
                for c in body["items"]
            ],
            body["has_more"],
        )

    async def store_large(
        self, project: UUID, sha256: str, size: int, chunks: AsyncIterator[bytes]
    ) -> None:
        path = f"/{project}/large-files/{sha256}"
        await self._call("PUT", path, params={"size": size}, content=chunks)

    async def commit(self, project: UUID, request: CommitRequest) -> str:
        body = {
            "request_id": str(request.request_id),
            "author": {"name": request.author.name, "email": request.author.email},
            "message": request.message,
            "writes": [
                {
                    "path": w.path,
                    "content": None if w.content is None else base64.b64encode(w.content).decode(),
                    "expected": w.expected,
                    "from_path": w.from_path,
                }
                for w in request.writes
            ],
        }
        return (await self._call("POST", f"/{project}/commits", json=body))["commit"]

    async def members(self, project: UUID, *, inherited: bool = False) -> list[RepoMember]:
        params = {"inherited": inherited}
        return [_member(m) for m in await self._call("GET", f"/{project}/members", params=params)]

    async def set_members(self, project: UUID, wanted: Mapping[UUID, Level]) -> list[SetResult]:
        out: list[SetResult] = []
        # 逐个：接口一次最多设 50 个人，一批一批设
        for some in batched(wanted.items(), _MEMBERS_BATCH, strict=False):
            body = {"members": [{"uid": str(uid), "level": level.code} for uid, level in some]}
            out += [_set(r) for r in await self._call("PUT", f"/{project}/members", json=body)]
        return out

    async def share_with_everyone(self, project: UUID, on: bool) -> None:
        await self._call("PUT", f"/{project}/everyone", json={"on": on})

    async def open_account(self, project: UUID, uid: str) -> SetResult:
        return _set(await self._call("PUT", f"/{project}/accounts/{uid}"))

    async def drop_unlinked(self, project: UUID, username: str) -> None:
        await self._call("DELETE", f"/{project}/unlinked/{quote(username, safe='')}")


def _json(r: httpx.Response) -> Any:
    try:
        return r.json()
    except ValueError:
        return None


async def _chunks(r: httpx.Response) -> AsyncIterator[bytes]:
    try:
        async for chunk in r.aiter_bytes():
            yield chunk
    except httpx.HTTPError as exc:
        logger.warning("读文件读到一半断了：%r", exc)
        raise repo_error(RepoFault.UNREACHABLE) from exc
