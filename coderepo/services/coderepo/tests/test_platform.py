from __future__ import annotations

import base64
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_coderepo.accounts import Account
from atlas_coderepo.db.session import get_sessionmaker
from atlas_coderepo.errors import CodeRepoError
from atlas_coderepo.instances import Instance
from atlas_coderepo.settings import get_settings
from atlas_coderepo.wiring import CodeRepo
from atlas_kmsclient import KmsClient
from atlas_tenancy import SystemReason, TenantScope
from conftest import LOCAL_KMS, make_app
from fakes import OTHER_TENANT, TENANT, FakeUserCenter, Hosts
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import SecretStr
from sqlalchemy import select

HOST = "git.platform.test"
ADMIN_TOKEN = "demo_platform_admin_0001"
LIN = "00000000-0000-7000-8000-000000000001"
BOT = "00000000-0000-7000-8000-000000000002"


@dataclass
class FakePlatform:
    token: str = ADMIN_TOKEN
    users: dict[str, dict[str, Any]] = field(default_factory=dict)
    passwords: dict[str, str] = field(default_factory=dict)
    orgs: dict[str, dict[str, Any]] = field(default_factory=dict)
    teams: dict[int, dict[str, Any]] = field(default_factory=dict)
    members: dict[int, list[str]] = field(default_factory=dict)
    tokens: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)
    refuse_tokens: set[str] = field(default_factory=set)
    calls: list[tuple[str, str]] = field(default_factory=list)
    next_id: int = 100

    def new_id(self) -> int:
        self.next_id += 1
        return self.next_id

    def add_user(self, login: str, email: str, **over: Any) -> dict[str, Any]:
        self.users[login] = {
            "id": self.new_id(),
            "login": login,
            "email": email,
            "prohibit_login": False,
            **over,
        }
        return self.users[login]

    def app(self) -> FastAPI:
        app = FastAPI()
        gt = self

        @app.middleware("http")
        async def admin_only(request: Request, call_next: Any) -> Any:
            gt.calls.append((request.method, request.url.path.removeprefix("/api/v1")))
            sent = request.headers.get("authorization") or ""
            if "/tokens" in request.url.path:
                login = request.url.path.split("/")[4]
                own = base64.b64encode(f"{login}:{gt.passwords.get(login)}".encode()).decode()
                if sent != f"Basic {own}":
                    return JSONResponse({"message": "auth required"}, status_code=401)
            elif "/info/lfs/" in request.url.path:
                own = base64.b64encode(f"token:{gt.token}".encode()).decode()
                if sent != f"Basic {own}":
                    return JSONResponse({"Message": "Unauthorized"}, status_code=401)
            elif sent != f"token {gt.token}":
                return JSONResponse({"message": "invalid token"}, status_code=401)
            return await call_next(request)

        @app.get("/api/v1/orgs/{name}")
        async def org(name: str) -> Any:
            return gt.orgs.get(name) or JSONResponse({"message": "not found"}, status_code=404)

        @app.post("/api/v1/orgs")
        async def create_org(request: Request) -> Any:
            body = await request.json()
            if body["username"] in gt.orgs or body["username"] in gt.users:
                return JSONResponse({"message": "user already exists"}, status_code=422)
            gt.orgs[body["username"]] = body
            return JSONResponse(body, status_code=201)

        @app.get("/api/v1/orgs/{name}/teams")
        async def teams(name: str) -> Any:
            return [t for t in gt.teams.values() if t["org"] == name]

        @app.post("/api/v1/orgs/{name}/teams")
        async def create_team(name: str, request: Request) -> Any:
            team = {**await request.json(), "id": gt.new_id(), "org": name}
            gt.teams[team["id"]] = team
            return JSONResponse(team, status_code=201)

        @app.put("/api/v1/teams/{team_id}/members/{login}")
        async def join(team_id: int, login: str) -> Any:
            gt.members.setdefault(team_id, []).append(login)
            return Response(status_code=204)

        @app.post("/api/v1/admin/users")
        async def create(request: Request) -> Any:
            body = await request.json()
            if body["username"] in gt.users or body["username"] in gt.orgs:
                return JSONResponse({"message": "user already exists"}, status_code=409)
            if any(u["email"] == body["email"] for u in gt.users.values()):
                return JSONResponse({"message": "e-mail already in use"}, status_code=409)
            gt.passwords[body["username"]] = body.pop("password")
            return JSONResponse(
                gt.add_user(body["username"], body.pop("email"), **body), status_code=201
            )

        @app.get("/api/v1/admin/emails/search")
        async def emails(q: str) -> Any:
            return [
                {"email": u["email"], "user_id": u["id"], "username": u["login"]}
                for u in gt.users.values()
                if q in u["email"]
            ]

        @app.get("/api/v1/users/search")
        async def search(uid: int) -> Any:
            return {"ok": True, "data": [u for u in gt.users.values() if u["id"] == uid]}

        @app.patch("/api/v1/admin/users/{login}")
        async def edit(login: str, request: Request) -> Any:
            body = await request.json()
            assert body.pop("login_name") == login and body.pop("source_id") == 0
            if "password" in body:
                gt.passwords[login] = body.pop("password")
            gt.users[login].update(body)
            return gt.users[login]

        @app.delete("/api/v1/users/{login}/tokens/{name}")
        async def drop_token(login: str, name: str) -> Any:
            gone = gt.tokens.get(login, {}).pop(name, None)
            return Response(status_code=204 if gone else 404)

        @app.post("/api/v1/users/{login}/tokens")
        async def new_token(login: str, request: Request) -> Any:
            if login in gt.refuse_tokens:
                return JSONResponse({"message": "boom"}, status_code=500)
            body = await request.json()
            mine = gt.tokens.setdefault(login, {})
            if body["name"] in mine:
                return JSONResponse({"message": "name used"}, status_code=400)
            mine[body["name"]] = {**body, "sha1": f"demo_{login}_{gt.new_id()}"}
            return JSONResponse(mine[body["name"]], status_code=201)

        return app


@dataclass
class Platform:
    http: httpx.AsyncClient
    gitea: FakePlatform
    hosts: Hosts

    async def sync(
        self, *subjects: dict[str, Any], tenant: UUID = TENANT, code: str = "xinghe", **headers: str
    ) -> httpx.Response:
        return await self.http.post(
            "/internal/v1/git-accounts/sync",
            json={"tenant_code": code, "tenant_name": "星河科技", "subjects": list(subjects)},
            headers={"X-Caller-App": "usercenter", "X-Tenant-Id": str(tenant), **headers},
        )

    async def tokens(self, uid: str, tenant: UUID = TENANT) -> list[dict[str, Any]]:
        r = await self.http.get(
            f"/internal/v1/subjects/{uid}/git-tokens",
            headers={"X-Caller-App": "atlas", "X-Tenant-Id": str(tenant)},
        )
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        return r.json()


def lin(**over: Any) -> dict[str, Any]:
    return {"uid": LIN, "account": "LinXiao", "name": "林晓", "active": True, **over}


def bot(**over: Any) -> dict[str, Any]:
    return {"uid": BOT, "account": "dw-abc123", "name": "制度助手", "active": True, **over}


@pytest.fixture
async def platform(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Platform]:
    settings = get_settings()
    monkeypatch.setattr(settings, "platform_gitea_url", f"https://{HOST}/")
    monkeypatch.setattr(settings, "platform_gitea_token", SecretStr(ADMIN_TOKEN))
    gitea = FakePlatform()
    hosts = Hosts({HOST: gitea.app()})
    app = make_app(FakeUserCenter(), hosts)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://coderepo"
    ) as http:
        yield Platform(http, gitea, hosts)


async def _rows(model: type[Any]) -> list[Any]:
    with TenantScope.system(SystemReason.SWEEP):
        async with get_sessionmaker()() as session:
            return list(await session.scalars(select(model)))


async def test_new_users_get_an_account_and_a_token(platform: Platform) -> None:
    r = await platform.sync(lin(), bot())
    assert r.status_code == 200, r.text
    assert [(x["uid"], x["outcome"]) for x in r.json()] == [(LIN, "ready"), (BOT, "ready")]

    gt = platform.gitea
    assert set(gt.users) == {"xinghe-linxiao", "xinghe-dw-abc123"}
    user = gt.users["xinghe-linxiao"]
    assert user["email"] == f"{LIN}@users.atlas.internal"
    assert user["restricted"] is True and user["visibility"] == "private"
    assert user["must_change_password"] is False
    assert user["max_repo_creation"] == 0 and user["allow_create_organization"] is False
    assert gt.orgs["xinghe"]["visibility"] == "private"
    [team] = gt.teams.values()
    assert team["name"] == "everyone" and team["includes_all_repositories"] is False
    assert gt.members[team["id"]] == ["xinghe-linxiao", "xinghe-dw-abc123"]
    assert gt.tokens["xinghe-linxiao"]["atlas-agent"]["scopes"] == ["write:repository"]

    [mine] = await platform.tokens(LIN)
    assert mine["username"] == "xinghe-linxiao"
    assert mine["token"] == gt.tokens["xinghe-linxiao"]["atlas-agent"]["sha1"]
    assert (mine["base_url"], mine["path_prefix"]) == (f"https://{HOST}", "/xinghe/")
    [its] = await platform.tokens(BOT)
    assert its["token"] == gt.tokens["xinghe-dw-abc123"]["atlas-agent"]["sha1"]


async def test_secrets_are_stored_only_as_ciphertext(platform: Platform) -> None:
    await platform.sync(lin())
    plain = platform.gitea.tokens["xinghe-linxiao"]["atlas-agent"]["sha1"]
    [account] = await _rows(Account)
    [instance] = await _rows(Instance)
    assert account.token_kms and plain not in account.token_kms
    assert (
        ADMIN_TOKEN not in instance.credential_kms and ADMIN_TOKEN not in instance.credential_hint
    )


async def test_syncing_again_changes_nothing(platform: Platform) -> None:
    await platform.sync(lin())
    before = await platform.tokens(LIN)
    platform.gitea.calls.clear()
    assert (await platform.sync(lin())).json()[0]["outcome"] == "ready"
    assert platform.gitea.calls == []
    assert await platform.tokens(LIN) == before


async def test_disabling_stops_the_account_and_enabling_restores_it(platform: Platform) -> None:
    await platform.sync(lin())
    before = await platform.tokens(LIN)
    r = await platform.sync(lin(active=False), bot(active=False))
    assert [x["outcome"] for x in r.json()] == ["suspended", "suspended"]
    assert platform.gitea.users["xinghe-linxiao"]["prohibit_login"] is True
    assert "xinghe-dw-abc123" not in platform.gitea.users
    assert await platform.tokens(LIN) == []

    await platform.sync(lin())
    assert platform.gitea.users["xinghe-linxiao"]["prohibit_login"] is False
    assert await platform.tokens(LIN) == before


async def test_a_failed_token_is_retried_without_a_second_account(platform: Platform) -> None:
    platform.gitea.refuse_tokens.add("xinghe-linxiao")
    r = await platform.sync(lin(), bot())
    assert [x["outcome"] for x in r.json()] == ["failed", "ready"]
    assert r.json()[0]["reason"]
    assert await platform.tokens(LIN) == []

    platform.gitea.refuse_tokens.clear()
    platform.gitea.tokens["xinghe-linxiao"] = {"atlas-agent": {"sha1": "demo_lost"}}
    assert (await platform.sync(lin())).json()[0]["outcome"] == "ready"
    assert set(platform.gitea.users) == {"xinghe-linxiao", "xinghe-dw-abc123"}
    assert (await platform.tokens(LIN))[0]["token"] != "demo_lost"


async def test_an_account_created_before_a_crash_is_taken_back(platform: Platform) -> None:
    left = platform.gitea.add_user("xinghe-linxiao", f"{LIN}@users.atlas.internal")
    await platform.sync(lin())
    [account] = await _rows(Account)
    assert account.remote_user_id == str(left["id"])
    assert list(platform.gitea.users) == ["xinghe-linxiao"]


async def test_names_taken_by_others_are_never_taken_over(platform: Platform) -> None:
    platform.gitea.orgs["xinghe"] = {"username": "xinghe", "description": "atlas:someone-else"}
    platform.gitea.add_user("xinghe2-linxiao", "other@company.com")
    await platform.sync(lin())
    [instance] = await _rows(Instance)
    [account] = await _rows(Account)
    assert instance.org == "xinghe2"
    assert account.username == "xinghe2-linxiao2"


async def test_long_names_fit_and_stay_distinct(platform: Platform) -> None:
    code = "a-very-long-company-code-for-git"
    long = "abcdefghijklmnopqrstuvwxyz012345"
    await platform.sync(lin(account=long), bot(account=long), code=code)
    names = list(platform.gitea.users)
    assert len(set(names)) == 2 and all(len(n) < 40 for n in names)


async def test_the_platform_gitea_may_sit_inside_the_platform_network() -> None:
    kms = KmsClient(LOCAL_KMS)
    repo = CodeRepo.build(get_settings(), kms=kms)
    instance = Instance(
        kind="gitea",
        name="平台 Git 服务",
        base_url="http://127.0.0.1:9",
        credential_kms=await kms.encrypt("coderepo.instance-credential", SecretStr(ADMIN_TOKEN)),
        health="unreachable",
        provided=True,
    )
    try:
        with pytest.raises(CodeRepoError) as own:
            await (await repo.factory.platform(instance)).info()
        with pytest.raises(CodeRepoError) as company:
            await (await repo.factory.build(instance)).info()
    finally:
        await repo.factory.aclose()
        await repo.uc.aclose()
    assert own.value.code == "INSTANCE_UNREACHABLE"
    assert company.value.code == "ADDRESS_BLOCKED"


async def test_companies_are_kept_apart(platform: Platform) -> None:
    await platform.sync(lin())
    await platform.sync(bot(account="linxiao"), tenant=OTHER_TENANT, code="lanhai")
    assert set(platform.gitea.orgs) == {"xinghe", "lanhai"}
    assert set(platform.gitea.users) == {"xinghe-linxiao", "lanhai-linxiao"}
    assert await platform.tokens(LIN, tenant=OTHER_TENANT) == []
    assert [t["path_prefix"] for t in await platform.tokens(BOT, tenant=OTHER_TENANT)] == [
        "/lanhai/"
    ]


async def test_the_shared_instance_is_not_managed_by_companies(platform: Platform) -> None:
    await platform.sync(lin())
    uc = FakeUserCenter()
    admin = uc.add("李工", "ligong", all_level="OWNER")
    app = make_app(uc, platform.hosts)
    [instance] = await _rows(Instance)
    headers = {"X-Uid": admin.uid, "X-Tenant-Id": str(TENANT), "X-Caller-App": "gateway"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://coderepo"
    ) as http:
        assert (await http.get("/v1/instances", headers=headers)).json() == []
        r = await http.get(f"/v1/instances/{instance.instance_uuid}/members", headers=headers)
        assert r.status_code == 404
        r = await http.get("/internal/v1/instances", headers={**headers, "X-Caller-App": "atlas"})
        assert r.json() == []


async def test_a_new_admin_token_is_picked_up(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    await platform.sync(lin())
    platform.gitea.token = "demo_platform_admin_0002"
    monkeypatch.setattr(
        get_settings(), "platform_gitea_token", SecretStr("demo_platform_admin_0002")
    )
    assert (await platform.sync(bot())).json()[0]["outcome"] == "ready"


async def test_only_the_right_services_may_call(platform: Platform) -> None:
    r = await platform.sync(lin(), **{"X-Caller-App": "atlas"})
    assert (r.status_code, r.json()["code"]) == (403, "INTERNAL_ONLY")
    r = await platform.sync(lin(), **{"X-Tenant-Id": ""})
    assert r.status_code == 401
    r = await platform.http.get(
        f"/internal/v1/subjects/{LIN}/git-tokens",
        headers={"X-Caller-App": "usercenter", "X-Tenant-Id": str(TENANT)},
    )
    assert (r.status_code, r.json()["code"]) == (403, "INTERNAL_ONLY")


async def test_without_a_platform_gitea_nothing_is_opened(
    platform: Platform, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "platform_gitea_url", "")
    r = await platform.sync(lin())
    assert (r.status_code, r.json()["code"]) == (409, "PLATFORM_GIT_OFF")
    assert await platform.tokens(LIN) == []
