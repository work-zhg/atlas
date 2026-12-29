from __future__ import annotations

import base64
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from itertools import batched
from typing import Any
from urllib.parse import quote

from ...errors import Invalid, NotFound
from ..files import (
    HostAuthor,
    HostCommit,
    HostCommits,
    HostFile,
    HostRepo,
    HostStream,
    HostWrite,
)
from .gitea import GiteaHost, _datetime

__all__ = ["GiteaFiles"]

TREE_PAGE = 1000
COMMITS_PAGE = 50
POINTER_BATCH = 30
POINTER_SIZES = range(126, 140)
_REGULAR = {"100644", "100755"}


def _repo(r: dict[str, Any]) -> HostRepo:
    return HostRepo(
        id=str(r["id"]),
        path=str(r["full_name"]),
        name=str(r["name"]),
        default_branch=str(r.get("default_branch") or "main"),
        web_url=str(r.get("html_url") or ""),
        clone_url=str(r.get("clone_url") or ""),
        ssh_url=str(r.get("ssh_url") or ""),
        empty=bool(r.get("empty")),
        archived=bool(r.get("archived")),
    )


def _commit(c: dict[str, Any]) -> HostCommit:
    said = c["commit"]
    author = said.get("author") or {}
    at = _datetime(author.get("date")) or _datetime(c.get("created"))
    if at is None:
        raise Invalid("INSTANCE_REJECTED", f"Gitea 返回的提交 {c['sha']} 没有时间")
    return HostCommit(
        id=str(c["sha"]),
        parents=[str(p["sha"]) for p in c.get("parents") or []],
        author=HostAuthor(str(author.get("name") or ""), str(author.get("email") or "")),
        at=at,
        message=str(said.get("message") or ""),
    )


class GiteaFiles(GiteaHost):
    async def create_repo(self, owner: str, name: str, description: str) -> HostRepo | None:
        r = await self.request(
            "POST",
            f"/orgs/{quote(owner, safe='')}/repos",
            json={
                "name": name,
                "description": description[:255],
                "private": True,
                "auto_init": False,
                "default_branch": "main",
            },
        )
        if r.status_code == 409:
            return None
        if r.status_code >= 400:
            raise self.rejected(r)
        return _repo(r.json())

    async def repo(self, repo_id: str) -> HostRepo:
        return _repo(await self.get_json(f"/repositories/{quote(repo_id, safe='')}"))

    async def repo_at(self, path: str) -> HostRepo | None:
        r = await self.request("GET", f"/repos/{path}")
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise self.rejected(r)
        return _repo(r.json())

    async def head(self, path: str, branch: str) -> str | None:
        try:
            r = await self.request("GET", f"/repos/{path}/branches/{quote(branch, safe='')}")
        except NotFound:
            return None
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise self.rejected(r)
        return str(r.json()["commit"]["id"])

    async def tree(self, path: str, commit: str, *, limit: int) -> list[HostFile] | None:
        rows: list[dict[str, Any]] = []
        page, more = 1, True
        while more:
            r = await self.request(
                "GET",
                f"/repos/{path}/git/trees/{quote(commit, safe='')}",
                params={"recursive": "true", "page": page, "per_page": TREE_PAGE},
            )
            if r.status_code in (400, 404):
                raise NotFound("COMMIT_NOT_FOUND", f"仓库里没有提交 {commit}")
            if r.status_code >= 400:
                raise self.rejected(r)
            body = r.json()
            rows += [
                e
                for e in body.get("tree") or []
                if e.get("type") == "blob" and e.get("mode") in _REGULAR
            ]
            if len(rows) > limit:
                return None
            more, page = bool(body.get("truncated")), page + 1
        large = await self._pointers(
            path, commit, [str(e["path"]) for e in rows if e.get("size") in POINTER_SIZES]
        )
        out = []
        for e in rows:
            name, git_id = str(e["path"]), str(e["sha"])
            blob_id, size = large.get(name, (git_id, int(e.get("size") or 0)))
            out.append(HostFile(name, git_id, blob_id, size))
        return out

    async def _pointers(
        self, path: str, commit: str, files: Sequence[str]
    ) -> dict[str, tuple[str, int]]:
        out: dict[str, tuple[str, int]] = {}
        # 逐个：Gitea 一次最多给 30 个文件的大文件信息，一批一批问
        for some in batched(files, POINTER_BATCH, strict=False):
            r = await self.request(
                "POST",
                f"/repos/{path}/file-contents",
                params={"ref": commit},
                json={"files": list(some)},
            )
            if r.status_code >= 400:
                raise self.rejected(r)
            for f in r.json() or []:
                if f and f.get("lfs_oid"):
                    out[str(f["path"])] = (str(f["lfs_oid"]), int(f.get("lfs_size") or 0))
        return out

    @asynccontextmanager
    async def open_file(self, path: str, commit: str, file: str) -> AsyncIterator[HostStream]:
        async with self.stream(
            f"/repos/{path}/media/{quote(file, safe='/')}", params={"ref": commit}
        ) as r:
            if r.status_code == 404:
                raise NotFound("FILE_NOT_FOUND", f"这次提交里没有文件 {file}")
            if r.status_code >= 400:
                raise self.rejected(r)
            size = r.headers.get("content-length")
            plain = "content-encoding" not in r.headers
            yield HostStream(int(size) if size and plain else None, r.aiter_bytes())

    async def commits(
        self, path: str, start: str, *, file: str | None = None, page: int = 1
    ) -> HostCommits:
        r = await self.request(
            "GET",
            f"/repos/{path}/commits",
            params={
                "sha": start,
                "path": file,
                "page": page,
                "limit": COMMITS_PAGE,
                "stat": "false",
                "verification": "false",
                "files": "false",
            },
        )
        if r.status_code == 404:
            raise NotFound("COMMIT_NOT_FOUND", f"仓库里没有提交 {start}")
        if r.status_code >= 400:
            raise self.rejected(r)
        return HostCommits(
            [_commit(c) for c in r.json() or []], r.headers.get("x-hasmore") == "true"
        )

    async def commit(
        self,
        path: str,
        branch: str,
        *,
        author: HostAuthor,
        message: str,
        writes: Sequence[HostWrite],
    ) -> str:
        files = []
        for w in writes:
            one: dict[str, Any] = {"operation": w.kind.value, "path": w.path}
            if w.content is not None:
                one["content"] = base64.b64encode(w.content).decode()
            if w.git_id:
                one["sha"] = w.git_id
            if w.from_path:
                one["from_path"] = w.from_path
            files.append(one)
        r = await self.request(
            "POST",
            f"/repos/{path}/contents",
            json={
                "branch": branch,
                "message": message,
                "author": {"name": author.name, "email": author.email},
                "files": files,
            },
            forbidden_is_token=False,
        )
        if r.status_code >= 400:
            raise self.rejected(r)
        return str(r.json()["commit"]["sha"])

    async def protect_history(self, path: str, branch: str) -> None:
        rules = await self.get_json(f"/repos/{path}/branch_protections")
        if any(rule.get("rule_name") == branch for rule in rules or []):
            return
        r = await self.request(
            "POST",
            f"/repos/{path}/branch_protections",
            json={"rule_name": branch, "enable_push": True, "enable_force_push": False},
        )
        if r.status_code >= 400:
            raise self.rejected(r)
