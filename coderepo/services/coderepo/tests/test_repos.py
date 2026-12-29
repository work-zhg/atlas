from __future__ import annotations

import base64
import hashlib
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import httpx
import pytest
from atlas_coderepo.access import Level
from atlas_coderepo.instances import HostFile, HostKind
from atlas_coderepo.repos import ChangeKind, Write
from atlas_coderepo.repos.changes import diff, plan
from atlas_coderepo.repos.levels import level_of, role_for
from atlas_coderepo.settings import get_settings
from conftest import make_app
from fakes import OTHER_TENANT, TENANT, FakeUserCenter, Hosts
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import SecretStr
from test_platform import ADMIN_TOKEN, BOT, HOST, LIN, FakePlatform

STRANGER = "00000000-0000-7000-8000-000000000099"


def _id(raw: bytes) -> str:
    return hashlib.sha1(raw).hexdigest()


@dataclass
class Repo:
    id: int
    path: str
    branch: str = "main"
    commits: list[dict[str, Any]] = field(default_factory=list)
    rules: list[dict[str, Any]] = field(default_factory=list)
    people: dict[str, str] = field(default_factory=dict)

    def out(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "full_name": self.path,
            "name": self.path.split("/")[1],
            "default_branch": self.branch,
            "html_url": f"https://{HOST}/{self.path}",
            "clone_url": f"https://{HOST}/{self.path}.git",
            "ssh_url": f"git@{HOST}:{self.path}.git",
            "empty": not self.commits,
            "archived": False,
        }

    def files(self, commit: str) -> dict[str, bytes] | None:
        return next((c["files"] for c in self.commits if c["sha"] == commit), None)

    def push(self, files: dict[str, bytes], message: str, author: dict[str, str]) -> str:
        sha = _id(f"{len(self.commits)}{message}".encode())
        parents = [{"sha": self.commits[-1]["sha"]}] if self.commits else []
        said = {"message": message, "author": {**author, "date": "2026-12-28T10:00:00+08:00"}}
        self.commits.append({"sha": sha, "commit": said, "parents": parents, "files": files})
        return sha


@dataclass
class FakeRepos(FakePlatform):
    repos: dict[str, Repo] = field(default_factory=dict)
    shared: set[tuple[int, str]] = field(default_factory=set)
    lfs: dict[bytes, tuple[str, int]] = field(default_factory=dict)
    refuse_commit: int = 0
    pushed_meanwhile: bool = False
    refuse_rules: bool = False

    def app(self) -> FastAPI:
        app = super().app()
        gt = self
        missing = JSONResponse({"message": "not found"}, status_code=404)

        @app.post("/api/v1/orgs/{org}/repos")
        async def create(org: str, request: Request) -> Any:
            body = await request.json()
            path = f"{org}/{body['name']}"
            if path in gt.repos:
                return JSONResponse({"message": "exists"}, status_code=409)
            assert body["private"] is True
            gt.repos[path] = Repo(gt.new_id(), path)
            return JSONResponse(gt.repos[path].out(), status_code=201)

        @app.get("/api/v1/repositories/{repo_id}")
        async def by_id(repo_id: int) -> Any:
            return next((r.out() for r in gt.repos.values() if r.id == repo_id), None) or missing

        @app.get("/api/v1/repos/{org}/{name}")
        async def by_path(org: str, name: str) -> Any:
            repo = gt.repos.get(f"{org}/{name}")
            return repo.out() if repo else missing

        @app.get("/api/v1/repos/{org}/{name}/branches/{branch}")
        async def head(org: str, name: str, branch: str) -> Any:
            repo = gt.repos.get(f"{org}/{name}")
            if repo is None:
                return Response(status_code=301, headers={"Location": "/elsewhere"})
            if not repo.commits or branch != repo.branch:
                return missing
            return {"commit": {"id": repo.commits[-1]["sha"]}}

        @app.get("/api/v1/repos/{org}/{name}/branch_protections")
        async def rules(org: str, name: str) -> Any:
            return gt.repos[f"{org}/{name}"].rules

        @app.post("/api/v1/repos/{org}/{name}/branch_protections")
        async def protect(org: str, name: str, request: Request) -> Any:
            if gt.refuse_rules:
                return JSONResponse({"message": "boom"}, status_code=500)
            gt.repos[f"{org}/{name}"].rules.append(await request.json())
            return JSONResponse({}, status_code=201)

        @app.get("/api/v1/repos/{org}/{name}/git/trees/{sha}")
        async def tree(org: str, name: str, sha: str, page: int, per_page: int) -> Any:
            files = gt.repos[f"{org}/{name}"].files(sha)
            if files is None:
                return JSONResponse({"message": "sha not found"}, status_code=400)
            rows = [{"type": "tree", "mode": "040000", "path": "docs", "sha": "0" * 40}]
            rows += [
                {"type": "blob", "mode": "100644", "path": p, "sha": _id(raw), "size": len(raw)}
                for p, raw in files.items()
            ]
            start = (page - 1) * per_page
            return {
                "tree": rows[start : start + per_page],
                "truncated": len(rows) > page * per_page,
            }

        @app.post("/api/v1/repos/{org}/{name}/file-contents")
        async def pointers(org: str, name: str, ref: str, request: Request) -> Any:
            files = gt.repos[f"{org}/{name}"].files(ref) or {}
            asked = (await request.json())["files"]
            assert len(asked) <= 30
            out = []
            for p in asked:
                oid, size = gt.lfs.get(files[p], (None, None))
                out.append({"path": p, "lfs_oid": oid, "lfs_size": size})
            return out

        @app.get("/api/v1/repos/{org}/{name}/media/{file:path}")
        async def media(org: str, name: str, file: str, ref: str) -> Any:
            raw = (gt.repos[f"{org}/{name}"].files(ref) or {}).get(file)
            return missing if raw is None else Response(raw)

        @app.get("/api/v1/repos/{org}/{name}/commits")
        async def log(org: str, name: str, sha: str, page: int, limit: int) -> Any:
            repo = gt.repos[f"{org}/{name}"]
            shas = [c["sha"] for c in repo.commits]
            if sha not in shas:
                return missing
            rows = repo.commits[: shas.index(sha) + 1][::-1]
            some = rows[(page - 1) * limit : page * limit]
            return JSONResponse(
                [{k: v for k, v in c.items() if k != "files"} for c in some],
                headers={"X-HasMore": str(len(rows) > page * limit).lower()},
            )

        @app.post("/api/v1/repos/{org}/{name}/contents")
        async def commit(org: str, name: str, request: Request) -> Any:
            repo, body = gt.repos[f"{org}/{name}"], await request.json()
            if gt.pushed_meanwhile:
                repo.push({}, "别人推送", {"name": "x", "email": "x@x"})
            if gt.refuse_commit or gt.pushed_meanwhile:
                return JSONResponse({"message": "no"}, status_code=gt.refuse_commit or 422)
            files = dict(repo.commits[-1]["files"]) if repo.commits else {}
            for f in body["files"]:
                old = files.pop(f.get("from_path") or f["path"], None)
                assert f.get("sha") == (_id(old) if old is not None else None)
                if f["operation"] == "delete":
                    continue
                files[f["path"]] = base64.b64decode(f["content"]) if "content" in f else old
            sha = repo.push(files, body["message"], body["author"])
            return JSONResponse({"commit": {"sha": sha}}, status_code=201)

        @app.get("/api/v1/repos/{org}/{name}/collaborators")
        async def people(org: str, name: str) -> Any:
            return [gt.users[u] for u in gt.repos[f"{org}/{name}"].people]

        @app.get("/api/v1/repos/{org}/{name}/collaborators/{login}")
        async def person(org: str, name: str, login: str) -> Any:
            there = login in gt.repos[f"{org}/{name}"].people
            return Response(status_code=204) if there else missing

        @app.get("/api/v1/repos/{org}/{name}/collaborators/{login}/permission")
        async def permission(org: str, name: str, login: str) -> Any:
            return {"permission": gt.repos[f"{org}/{name}"].people.get(login, "none")}

        @app.put("/api/v1/repos/{org}/{name}/collaborators/{login}")
        async def add(org: str, name: str, login: str, request: Request) -> Any:
            gt.repos[f"{org}/{name}"].people[login] = (await request.json())["permission"]
            return Response(status_code=204)

        @app.delete("/api/v1/repos/{org}/{name}/collaborators/{login}")
        async def remove(org: str, name: str, login: str) -> Any:
            gt.repos[f"{org}/{name}"].people.pop(login)
            return Response(status_code=204)

        @app.put("/api/v1/teams/{team}/repos/{org}/{name}")
        async def share(team: int, org: str, name: str) -> Any:
            gt.shared.add((team, f"{org}/{name}"))
            return Response(status_code=204)

        @app.delete("/api/v1/teams/{team}/repos/{org}/{name}")
        async def unshare(team: int, org: str, name: str) -> Any:
            if (team, f"{org}/{name}") not in gt.shared:
                return missing
            gt.shared.remove((team, f"{org}/{name}"))
            return Response(status_code=204)

        return app


@dataclass
class Wiki:
    http: httpx.AsyncClient
    gitea: FakeRepos

    async def call(
        self, method: str, path: str = "", *, tenant: Any = TENANT, app: str = "wiki", **kw: Any
    ) -> httpx.Response:
        headers = {"X-Caller-App": app, "X-Tenant-Id": str(tenant)}
        return await self.http.request(method, f"/internal/v1/repos{path}", headers=headers, **kw)

    async def open_company(self, tenant: Any = TENANT, code: str = "xinghe") -> None:
        people = [
            {"uid": LIN, "account": f"lin-{code}", "name": "林晓", "active": True},
            {"uid": BOT, "account": f"bot-{code}", "name": "制度助手", "active": True},
        ]
        r = await self.http.post(
            "/internal/v1/git-accounts/sync",
            headers={"X-Caller-App": "usercenter", "X-Tenant-Id": str(tenant)},
            json={"tenant_code": code, "tenant_name": code, "subjects": people},
        )
        assert r.status_code == 200, r.text

    async def create(self, key: str = "p1", name: str = "Dingdan Houtai", **kw: Any) -> Any:
        return await self.call("POST", json={"key": key, "name": name}, **kw)

    async def commit(self, *writes: dict[str, Any], key: str = "p1", **over: Any) -> Any:
        body = {
            "request_id": str(uuid4()),
            "author": {"name": "林晓", "email": "lin@example.com"},
            "message": "改一下",
            "writes": list(writes),
            **over,
        }
        return await self.call("POST", f"/{key}/commits", json=body)

    async def tree(self, commit: str, key: str = "p1") -> dict[str, dict[str, Any]]:
        r = await self.call("GET", f"/{key}/tree", params={"commit": commit})
        assert r.status_code == 200, r.text
        return {f["path"]: f for f in r.json()}


def put(path: str, text: str, **kw: Any) -> dict[str, Any]:
    return {"path": path, "content": base64.b64encode(text.encode()).decode(), **kw}


@pytest.fixture
async def wiki(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Wiki]:
    settings = get_settings()
    monkeypatch.setattr(settings, "platform_gitea_url", f"https://{HOST}")
    monkeypatch.setattr(settings, "platform_gitea_token", SecretStr(ADMIN_TOKEN))
    gitea = FakeRepos()
    app = make_app(FakeUserCenter(), Hosts({HOST: gitea.app()}))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://coderepo"
    ) as http:
        yield Wiki(http, gitea)


async def test_a_new_repo_is_private_and_its_history_is_protected(wiki: Wiki) -> None:
    early = await wiki.create()
    assert early.status_code == 409 and early.json()["code"] == "PLATFORM_GIT_PREPARING"
    await wiki.open_company()
    r = await wiki.create()
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["path"], body["provided"], body["empty"]) == ("xinghe/dingdan-houtai", True, True)
    [rule] = wiki.gitea.repos["xinghe/dingdan-houtai"].rules
    assert (rule["rule_name"], rule["enable_push"], rule["enable_force_push"]) == (
        "main",
        True,
        False,
    )


async def test_the_same_key_never_creates_a_second_repo(wiki: Wiki) -> None:
    await wiki.open_company()
    first = (await wiki.create()).json()
    assert (await wiki.create()).json() == first
    assert (await wiki.create("p2")).json()["path"] == "xinghe/dingdan-houtai2"
    assert len(wiki.gitea.repos) == 2


async def test_protection_that_failed_is_added_next_time(wiki: Wiki) -> None:
    await wiki.open_company()
    wiki.gitea.refuse_rules = True
    assert (await wiki.create()).status_code == 503
    wiki.gitea.refuse_rules = False
    assert (await wiki.create()).status_code == 201
    [repo] = wiki.gitea.repos.values()
    assert len(repo.rules) == 1


async def test_a_name_used_by_someone_else_is_left_alone(wiki: Wiki) -> None:
    await wiki.open_company()
    theirs = Repo(7, "xinghe/dingdan-houtai")
    theirs.push({"a.md": b"x"}, "别人的", {"name": "x", "email": "x@x"})
    wiki.gitea.repos[theirs.path] = theirs
    wiki.gitea.repos["xinghe/dingdan-houtai2"] = Repo(8, "xinghe/dingdan-houtai2")
    body = (await wiki.create()).json()
    assert body["path"] == "xinghe/dingdan-houtai2", "建完没来得及记下来的空仓库接着用"


async def test_companies_and_apps_only_reach_their_own_repos(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.open_company(OTHER_TENANT, "lanhai")
    await wiki.create()
    r = await wiki.call("GET", "/p1", tenant=OTHER_TENANT)
    assert r.status_code == 404 and r.json()["code"] == "REPO_NOT_FOUND"
    r = await wiki.call("GET", "/p1", app="atlas")
    assert r.status_code == 403 and r.json()["code"] == "INTERNAL_ONLY"


async def test_commits_are_read_back(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    r = await wiki.call("POST", "/heads", json={"keys": ["p1", "nope"]})
    assert r.json() == [
        {"key": "p1", "commit": None, "error": None},
        {"key": "nope", "commit": None, "error": "REPO_NOT_FOUND"},
    ]
    rid = str(uuid4())
    made = await wiki.commit(put("首页.md", "# 首页\n"), request_id=rid, message="新建项目")
    assert made.status_code == 201, made.text
    commit = made.json()["commit"]
    assert (await wiki.tree(commit))["首页.md"]["size"] == len("# 首页\n".encode())
    r = await wiki.call("GET", "/p1/file", params={"commit": commit, "path": "首页.md"})
    assert r.content.decode() == "# 首页\n"
    r = await wiki.call("GET", "/p1/file", params={"commit": commit, "path": "没有.md"})
    assert r.status_code == 404 and r.json()["code"] == "FILE_NOT_FOUND"
    [one] = (await wiki.call("GET", "/p1/commits", params={"start": commit})).json()["items"]
    assert (one["message"], one["request_id"], one["author_name"]) == ("新建项目", rid, "林晓")


async def test_a_repeated_request_is_not_committed_twice(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    rid = str(uuid4())
    first = (await wiki.commit(put("a.md", "1"), request_id=rid)).json()
    assert (await wiki.commit(put("a.md", "1"), request_id=rid)).json() == first
    assert len(wiki.gitea.repos["xinghe/dingdan-houtai"].commits) == 1


async def test_only_the_version_the_user_saw_is_replaced(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    commit = (await wiki.commit(put("a.md", "1"), put("b.md", "2"))).json()["commit"]
    seen = {p: f["blob_id"] for p, f in (await wiki.tree(commit)).items()}
    assert (await wiki.commit(put("a.md", "新", expected=seen["a.md"]))).status_code == 201
    late = await wiki.commit(
        put("b.md", "也改", expected=seen["b.md"]), put("a.md", "晚了", expected=seen["a.md"])
    )
    assert late.status_code == 409 and late.json()["code"] == "FILE_STALE"
    assert late.json()["details"]["path"] == "a.md"
    files = wiki.gitea.repos["xinghe/dingdan-houtai"].commits[-1]["files"]
    assert files == {"a.md": "新".encode(), "b.md": b"2"}, "一处对不上就都不做"


@pytest.mark.parametrize(
    ("meanwhile", "code"), [(True, "FILE_STALE"), (False, "INSTANCE_REJECTED")]
)
async def test_a_refusal_is_stale_only_when_someone_pushed(
    wiki: Wiki, meanwhile: bool, code: str
) -> None:
    await wiki.open_company()
    await wiki.create()
    await wiki.commit(put("a.md", "1"))
    wiki.gitea.pushed_meanwhile, wiki.gitea.refuse_commit = meanwhile, 422
    assert (await wiki.commit(put("b.md", "2"))).json()["code"] == code


async def test_large_files_show_the_real_id_and_size(
    wiki: Wiki, monkeypatch: pytest.MonkeyPatch
) -> None:
    await wiki.open_company()
    await wiki.create()
    pointer = "p" * 130
    wiki.gitea.lfs[pointer.encode()] = ("ab" * 32, 5_000_000)
    commit = (await wiki.commit(put("图.png", pointer), put("a.md", "x" * 130))).json()["commit"]
    files = await wiki.tree(commit)
    assert (files["图.png"]["blob_id"], files["图.png"]["size"]) == ("ab" * 32, 5_000_000)
    assert files["a.md"]["size"] == 130
    again = await wiki.commit(put("图.png", "新图", expected="ab" * 32))
    assert again.status_code == 201, "用页面上看到的编号就能提交新版本"


async def test_many_files_are_read_page_by_page_up_to_a_limit(
    wiki: Wiki, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atlas_coderepo.instances.adapters.gitea_files.TREE_PAGE", 10)
    monkeypatch.setattr(get_settings(), "repo_max_files", 25)
    await wiki.open_company()
    await wiki.create()
    commit = (await wiki.commit(*(put(f"{n}.md", "x") for n in range(25)))).json()["commit"]
    assert len(await wiki.tree(commit)) == 25
    commit = (await wiki.commit(put("多一个.md", "x"))).json()
    assert commit["commit"]
    r = await wiki.call("GET", "/p1/tree", params={"commit": commit["commit"]})
    assert r.status_code == 422 and r.json()["code"] == "REPO_TOO_LARGE"


async def test_a_rewritten_history_is_reported_as_a_missing_commit(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    commit = (await wiki.commit(put("a.md", "1"))).json()["commit"]
    r = await wiki.call("GET", "/p1/changes", params={"old": "0" * 40, "new": commit})
    assert r.status_code == 404 and r.json()["code"] == "COMMIT_NOT_FOUND"


async def test_a_repo_renamed_on_the_host_is_still_found(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    commit = (await wiki.commit(put("a.md", "1"))).json()["commit"]
    repo = wiki.gitea.repos.pop("xinghe/dingdan-houtai")
    repo.path = "xinghe/gai-ming"
    wiki.gitea.repos[repo.path] = repo
    [head] = (await wiki.call("POST", "/heads", json={"keys": ["p1"]})).json()
    assert head["commit"] == commit
    assert "a.md" in await wiki.tree(commit)


async def test_an_oversized_commit_is_refused_before_it_is_sent(
    wiki: Wiki, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "repo_commit_max_bytes", 10)
    await wiki.open_company()
    await wiki.create()
    r = await wiki.commit(put("a.md", "x" * 11))
    assert r.status_code == 422 and r.json()["code"] == "COMMIT_TOO_LARGE"


async def test_members_follow_the_list(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()

    async def put_members(**levels: str) -> dict[str, str]:
        uids = {"lin": LIN, "bot": BOT, "stranger": STRANGER}
        members = [{"uid": uids[who], "level": level} for who, level in levels.items()]
        r = await wiki.call("PUT", "/p1/members", json={"members": members})
        assert r.status_code == 200, r.text
        return {m["uid"]: m["outcome"] for m in r.json()}

    assert await put_members(lin="OWNER", bot="READ", stranger="READ") == {
        LIN: "done",
        BOT: "done",
        STRANGER: "no_account",
    }
    assert await put_members(lin="WRITE", bot="NONE", stranger="NONE") == {
        LIN: "done",
        BOT: "done",
        STRANGER: "done",
    }
    assert await put_members(bot="NONE") == {BOT: "done"}, "已经不在里面的，再移除也算成功"
    outsider = wiki.gitea.add_user("ci-robot", "ci@company.com")
    wiki.gitea.repos["xinghe/dingdan-houtai"].people[outsider["login"]] = "admin"
    rows = (await wiki.call("GET", "/p1/members")).json()
    assert [(m["uid"], m["level"]) for m in rows] == [(LIN, "WRITE"), (None, "OWNER")]


async def test_everyone_can_be_let_in_and_out(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    [team] = [t for t, info in wiki.gitea.teams.items() if info["name"] == "everyone"]
    assert (await wiki.call("PUT", "/p1/everyone", json={"on": True})).status_code == 204
    assert wiki.gitea.shared == {(team, "xinghe/dingdan-houtai")}
    for _ in range(2):
        assert (await wiki.call("PUT", "/p1/everyone", json={"on": False})).status_code == 204
    assert wiki.gitea.shared == set()


async def test_forgetting_a_repo_leaves_it_on_the_host(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    assert (await wiki.call("DELETE", "/p1")).status_code == 204
    assert (await wiki.call("GET", "/p1")).status_code == 404
    assert "xinghe/dingdan-houtai" in wiki.gitea.repos


def _files(**blobs: str) -> list[HostFile]:
    return [HostFile(f"{p}.md", f"git-{b}", b, 1) for p, b in blobs.items()]


def test_diff_tells_renames_from_new_files() -> None:
    old, new = _files(a="1", b="2", c="3", d="4"), _files(a="1", b="9", x="3", y="3")
    assert [(c.kind, c.path, c.old_path) for c in diff(old, new)] == [
        (ChangeKind.MODIFIED, "b.md", "b.md"),
        (ChangeKind.DELETED, "d.md", "d.md"),
        (ChangeKind.RENAMED, "x.md", "c.md"),
        (ChangeKind.ADDED, "y.md", None),
    ]


@pytest.mark.parametrize(
    "path",
    ["", "/a.md", "../a.md", "a/../b.md", "a//b.md", "./a.md", ".git/config", "x/.GIT/hooks"],
)
def test_paths_outside_the_repo_are_refused(path: str) -> None:
    with pytest.raises(Exception) as caught:
        plan({}, [Write(path, b"x")])
    assert getattr(caught.value, "code", None) == "INVALID_PATH"


@pytest.mark.parametrize(
    "write",
    [
        Write("a.md", b"x"),
        Write("a.md", None, "old"),
        Write("没有.md", None),
        Write("b.md", None, "1", "a.md"),
        Write("c.md", None, "old", "a.md"),
    ],
)
def test_writes_that_do_not_match_are_stale(write: Write) -> None:
    files = {f.path: f for f in _files(a="1", b="2")}
    with pytest.raises(Exception) as caught:
        plan(files, [write])
    assert getattr(caught.value, "code", None) == "FILE_STALE"


@pytest.mark.parametrize("kind", list(HostKind))
def test_levels_and_roles_map_both_ways(kind: HostKind) -> None:
    for level in (Level.READ, Level.WRITE, Level.OWNER):
        assert level_of(kind, role_for(kind, level)) is level
    assert level_of(HostKind.GITLAB, "guest") is Level.NONE
    assert level_of(HostKind.GITHUB, "maintain") is Level.WRITE
