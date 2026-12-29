from __future__ import annotations

import base64
import hashlib
import hmac
import json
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
from git_apply import git_apply
from pydantic import SecretStr
from test_platform import ADMIN_TOKEN, BOT, HOST, LIN, FakePlatform

POINTER = b"version https://git-lfs.github.com/spec/v1\n"
STRANGER = "00000000-0000-7000-8000-000000000099"


def _id(raw: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()


@dataclass
class Repo:
    id: int
    path: str
    branch: str = "main"
    commits: list[dict[str, Any]] = field(default_factory=list)
    rules: list[dict[str, Any]] = field(default_factory=list)
    people: dict[str, str] = field(default_factory=dict)
    hooks: list[dict[str, Any]] = field(default_factory=list)
    kb: int = 1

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
            "size": self.kb,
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
    stored: dict[str, bytes] = field(default_factory=dict)
    lfs_on: bool = True
    lost_answer: bool = False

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

        @app.get("/api/v1/orgs/{org}/repos")
        async def of_org(org: str, page: int, limit: int) -> Any:
            rows = [r.out() for r in gt.repos.values() if r.path.startswith(f"{org}/")]
            return rows[(page - 1) * limit : page * limit]

        @app.get("/api/v1/repos/{org}/{name}/hooks")
        async def hooks(org: str, name: str) -> Any:
            return gt.repos[f"{org}/{name}"].hooks

        @app.post("/api/v1/repos/{org}/{name}/hooks")
        async def add_hook(org: str, name: str, request: Request) -> Any:
            gt.repos[f"{org}/{name}"].hooks.append(await request.json())
            return JSONResponse({}, status_code=201)

        @app.post("/{org}/{name}.git/info/lfs/objects/batch")
        async def batch(org: str, name: str, request: Request) -> Any:
            if not gt.lfs_on:
                return missing
            assert request.headers["content-type"] == "application/vnd.git-lfs+json"
            [want] = (await request.json())["objects"]
            if want["oid"] in gt.stored:
                return {"objects": [want]}
            href = f"https://{HOST}/{org}/{name}.git/info/lfs/objects/{want['oid']}/{want['size']}"
            header = {
                "Authorization": request.headers["authorization"],
                "Transfer-Encoding": "chunked",
            }
            return {"objects": [want | {"actions": {"upload": {"href": href, "header": header}}}]}

        @app.put("/{org}/{name}.git/info/lfs/objects/{oid}/{size}")
        async def upload(org: str, name: str, oid: str, size: int, request: Request) -> Any:
            assert int(request.headers["content-length"]) == size
            assert "transfer-encoding" not in request.headers
            gt.stored[oid] = await request.body()
            return Response()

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
                new = base64.b64decode(f["content"]) if "content" in f else old
                assert new is None or not new.startswith(POINTER), "Gitea 会把指针再包成一个大文件"
                files[f["path"]] = new
            sha = repo.push(files, body["message"], body["author"])
            return JSONResponse({"commit": {"sha": sha}}, status_code=201)

        @app.post("/api/v1/repos/{org}/{name}/diffpatch")
        async def patch(org: str, name: str, request: Request) -> Any:
            repo, body = gt.repos[f"{org}/{name}"], await request.json()
            if gt.pushed_meanwhile:
                repo.push({}, "别人推送", {"name": "x", "email": "x@x"})
            files = git_apply(repo.commits[-1]["files"], body["content"])
            if isinstance(files, str):
                return JSONResponse({"message": files}, status_code=500)
            sha = repo.push(files, body["message"], body["author"])
            if gt.lost_answer:
                return JSONResponse({"message": "timeout"}, status_code=500)
            return {"commit": {"sha": sha}}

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
class Listener:
    down: bool = False
    heard: list[tuple[str, str, dict[str, str]]] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("连不上", request=request)
        body = json.loads(request.content)
        self.heard.append((body["key"], body["commit"], dict(request.headers)))
        return httpx.Response(204)


@dataclass
class Wiki:
    http: httpx.AsyncClient
    gitea: FakeRepos
    listener: Listener
    app: FastAPI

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
    monkeypatch.setattr(settings, "push_callback_url", "http://coderepo")
    monkeypatch.setattr(settings, "push_key", SecretStr("demo-push-key"))
    gitea, listener = FakeRepos(), Listener()
    hosts, transport = Hosts({HOST: gitea.app()}), httpx.MockTransport(listener)
    app = make_app(FakeUserCenter(), hosts, push_transport=transport)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://coderepo"
    ) as http:
        yield Wiki(http, gitea, listener, app)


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


async def store(
    wiki: Wiki, raw: bytes, *, size: int | None = None, sent: bytes | None = None
) -> Any:
    sha = hashlib.sha256(raw).hexdigest()
    return await wiki.call(
        "PUT",
        f"/p1/large-files/{sha}",
        params={"size": len(raw) if size is None else size},
        content=raw if sent is None else sent,
    )


async def test_large_files_are_stored_once(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    raw = b"video" * 1000
    for _ in range(2):
        r = await store(wiki, raw)
        assert r.status_code == 204, r.text
    assert list(wiki.gitea.stored.values()) == [raw]


async def test_a_large_file_that_arrives_broken_is_not_stored(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    raw = b"0123456789"
    for size, sent in ((10, b"012345678x"), (10, b"01234"), (10, raw + b"more"), (9, raw)):
        r = await store(wiki, raw, size=size, sent=sent)
        assert r.status_code == 422 and r.json()["code"] == "LARGE_FILE_BROKEN", r.text
    assert wiki.gitea.stored == {}


async def test_large_files_have_a_size_limit_and_need_lfs(
    wiki: Wiki, monkeypatch: pytest.MonkeyPatch
) -> None:
    await wiki.open_company()
    await wiki.create()
    r = await store(wiki, b"x", size=101 * 1024 * 1024)
    assert r.status_code == 422 and r.json()["code"] == "FILE_TOO_LARGE"
    wiki.gitea.lfs_on = False
    r = await store(wiki, b"x")
    assert r.status_code == 409 and r.json()["code"] == "NOT_SUPPORTED"


async def test_a_company_cannot_fill_the_shared_disk(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.open_company(OTHER_TENANT, "lanhai")
    await wiki.create()
    await wiki.create(tenant=OTHER_TENANT)
    first = (await wiki.commit(put("a.md", "一"))).json()["commit"]
    wiki.gitea.repos["xinghe/dingdan-houtai"].kb = 10 * 1024 * 1024
    for r in (await wiki.commit(put("b.md", "二")), await store(wiki, b"x")):
        assert r.status_code == 409 and r.json()["code"] == "NO_ROOM", r.text
    blob = (await wiki.tree(first))["a.md"]["blob_id"]
    r = await wiki.commit({"path": "a.md", "expected": blob})
    assert r.status_code == 201, "满了以后还能删"


def _pushed(ref: str = "refs/heads/main", commit: str = "c" * 40) -> bytes:
    said = {"ref": ref, "after": commit, "repository": {"default_branch": "main"}}
    return json.dumps(said).encode()


async def _hear(wiki: Wiki, body: bytes, *, secret: str | None = None, url: str = "") -> int:
    [hook] = wiki.gitea.repos["xinghe/dingdan-houtai"].hooks
    key = hook["config"]["secret"] if secret is None else secret
    signature = hmac.new(key.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-Gitea-Signature": signature}
    r = await wiki.http.post(url or hook["config"]["url"], content=body, headers=headers)
    await wiki.app.state.coderepo.pushes.settle()
    return r.status_code


async def test_a_push_is_passed_on_to_whoever_owns_the_repo(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    await wiki.create()
    [hook] = wiki.gitea.repos["xinghe/dingdan-houtai"].hooks
    assert (hook["events"], hook["active"]) == (["push"], True)
    assert await _hear(wiki, _pushed()) == 204
    [(key, commit, headers)] = wiki.listener.heard
    assert (key, commit) == ("p1", "c" * 40)
    assert (headers["x-caller-app"], headers["x-tenant-id"]) == ("coderepo", str(TENANT))


async def test_only_the_default_branch_matters(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    assert await _hear(wiki, _pushed("refs/heads/draft")) == 204
    assert await _hear(wiki, _pushed("refs/tags/v1")) == 204
    assert await _hear(wiki, _pushed(commit="0" * 40)) == 204
    assert await _hear(wiki, b"{}") == 422
    assert wiki.listener.heard == []


async def test_a_push_with_the_wrong_signature_is_refused(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    await wiki.create("p2", "Another")
    other = wiki.gitea.repos["xinghe/another"].hooks[0]["config"]
    assert await _hear(wiki, _pushed(), secret="demo-guess") == 401
    assert await _hear(wiki, _pushed(), url=other["url"]) == 401
    [mine] = wiki.gitea.repos["xinghe/dingdan-houtai"].hooks
    elsewhere = mine["config"]["url"].replace(str(TENANT), str(OTHER_TENANT))
    assert await _hear(wiki, _pushed(), url=elsewhere) == 401
    assert wiki.listener.heard == []


async def test_a_listener_that_is_down_does_not_fail_the_push(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    wiki.listener.down = True
    assert await _hear(wiki, _pushed()) == 204


def pointer(raw: bytes) -> bytes:
    return POINTER + f"oid sha256:{hashlib.sha256(raw).hexdigest()}\nsize {len(raw)}\n".encode()


async def _with_video(wiki: Wiki, raw: bytes) -> dict[str, dict[str, Any]]:
    await wiki.open_company()
    await wiki.create()
    await wiki.commit(put("说明.md", "hi  \n"))
    wiki.gitea.lfs[pointer(raw)] = (hashlib.sha256(raw).hexdigest(), len(raw))
    r = await wiki.commit(
        put("演示.mp4", pointer(raw).decode()), put(".gitattributes", "*.mp4 filter=lfs\n")
    )
    assert r.status_code == 201, r.text
    return await wiki.tree(r.json()["commit"])


async def test_pointers_are_committed_as_they_are(wiki: Wiki) -> None:
    raw = b"v" * 5000
    tree = await _with_video(wiki, raw)
    assert (tree["演示.mp4"]["blob_id"], tree["演示.mp4"]["size"]) == (
        hashlib.sha256(raw).hexdigest(),
        5000,
    )
    r = await wiki.commit(
        {
            "path": "视频/演示 2.mp4",
            "from_path": "演示.mp4",
            "expected": tree["演示.mp4"]["blob_id"],
        },
        put("说明.md", "改了\n", expected=tree["说明.md"]["blob_id"]),
    )
    assert r.status_code == 201, r.text
    [repo] = wiki.gitea.repos.values()
    now = repo.commits[-1]["files"]
    assert now["视频/演示 2.mp4"] == pointer(raw) and "演示.mp4" not in now
    assert now["说明.md"] == "改了\n".encode()
    assert repo.commits[-1]["commit"]["author"]["name"] == "林晓"


async def test_a_commit_whose_answer_was_lost_is_not_an_error(wiki: Wiki) -> None:
    tree = await _with_video(wiki, b"v" * 5000)
    wiki.gitea.lost_answer = True
    r = await wiki.commit({"path": "演示.mp4", "expected": tree["演示.mp4"]["blob_id"]})
    [repo] = wiki.gitea.repos.values()
    assert r.status_code == 201 and r.json()["commit"] == repo.commits[-1]["sha"]


async def test_large_files_and_someone_elses_push(wiki: Wiki) -> None:
    tree = await _with_video(wiki, b"v" * 5000)
    wiki.gitea.pushed_meanwhile = True
    r = await wiki.commit({"path": "演示.mp4", "expected": tree["演示.mp4"]["blob_id"]})
    assert r.status_code == 409 and r.json()["code"] == "FILE_STALE", r.text


async def test_an_empty_repo_cannot_start_with_a_large_file(wiki: Wiki) -> None:
    await wiki.open_company()
    await wiki.create()
    r = await wiki.commit(put("a.mp4", pointer(b"x").decode()))
    assert r.status_code == 409 and r.json()["code"] == "NOT_SUPPORTED"
