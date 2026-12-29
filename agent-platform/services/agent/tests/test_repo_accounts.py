from __future__ import annotations

import base64
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import httpx
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.credentials.delivery import CredentialDelivery, TurnCredentials
from atlas_agent.credentials.repo import CodeRepoClient, make_client, sweep_pending
from atlas_agent.credentials.sites.scanner import HostKeyScanner
from atlas_agent.db.models import KeyRegistration
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.settings import get_settings
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select

from tests.fake_uc import FakeUC
from tests.test_credential_store import FakeScanner, H, _add, _host_line, _thread

HOST = "gitlab.test"
INSTANCE = "01a2c0de-0000-7000-8000-000000000001"
SPEC = {"system_prompt": "p", "model": {"model": "claude-opus-5"}, "tool_names": []}


@dataclass
class FakeCodeRepo:
    uc: FakeUC
    instances: list[dict[str, Any]] = field(default_factory=list)
    accounts: dict[str, dict[str, str]] = field(default_factory=dict)
    keys: dict[str, dict[str, Any]] = field(default_factory=dict)
    down: bool = False
    reject_add: str | None = None
    git: dict[str, str] = field(default_factory=dict)
    git_url: str = "https://git.platform.test"
    seen: list[dict[str, str | None]] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    next_id: int = 9000

    def owner_of(self, uid: str) -> str | None:
        return (self.uc.digital.get(uid) or {}).get("owner_id")

    def app(self) -> FastAPI:
        app = FastAPI()
        cr = self

        def guard(request: Request, subject: str | None = None) -> JSONResponse | None:
            assert request.headers["x-caller-app"] == "atlas"
            cr.seen.append({k: request.headers.get(k) for k in ("x-uid", "x-tenant-id")})
            cr.calls.append(f"{request.method} {request.url.path.rsplit('/', 1)[-1]}")
            if cr.down:
                return JSONResponse({"code": "X", "message": "坏了"}, status_code=503)
            actor = request.headers.get("x-uid")
            if subject and actor != subject and cr.owner_of(subject) != actor:
                return JSONResponse(
                    {"code": "SUBJECT_FORBIDDEN", "message": "你不能替这个成员操作"},
                    status_code=403,
                )
            return None

        @app.get("/internal/v1/instances")
        async def instances(request: Request) -> Any:
            return guard(request) or cr.instances

        @app.get("/internal/v1/subjects/{uid}/accounts")
        async def accounts(uid: str, request: Request) -> Any:
            if (bad := guard(request, uid)) is not None:
                return bad
            names = {i["instance_id"]: i["name"] for i in cr.instances}
            return [
                {
                    "account_uuid": f"acc-{uid}-{iid}",
                    "instance_id": iid,
                    "instance_name": names.get(iid, ""),
                    "username": u,
                    "state": "linked",
                    "created_by_platform": True,
                    "external": cr.owner_of(uid) is not None,
                }
                for iid, u in cr.accounts.get(uid, {}).items()
            ]

        @app.get("/internal/v1/subjects/{uid}/git-tokens")
        async def git_tokens(uid: str, request: Request) -> Any:
            if (bad := guard(request)) is not None:
                return bad
            if uid not in cr.git:
                return []
            return [
                {
                    "instance_id": INSTANCE,
                    "base_url": cr.git_url,
                    "path_prefix": "/xinghe/",
                    "username": f"xinghe-{uid[-4:]}",
                    "token": cr.git[uid],
                }
            ]

        @app.post("/internal/v1/subjects/{uid}/accounts")
        async def create(uid: str, request: Request) -> Any:
            if (bad := guard(request, uid)) is not None:
                return bad
            body = await request.json()
            mine = cr.accounts.setdefault(uid, {})
            if body["instance_id"] in mine:
                return JSONResponse(
                    {
                        "code": "ACCOUNT_EXISTS",
                        "message": f"已经有账号 @{mine[body['instance_id']]}",
                    },
                    status_code=409,
                )
            mine[body["instance_id"]] = body.get("username") or f"atlas-{uid[:6]}"
            return JSONResponse(
                {
                    "account_uuid": f"acc-{uid}",
                    "instance_id": body["instance_id"],
                    "instance_name": "公司 GitLab",
                    "username": mine[body["instance_id"]],
                    "state": "linked",
                    "created_by_platform": True,
                    "external": True,
                },
                status_code=201,
            )

        @app.post("/internal/v1/subjects/{uid}/keys")
        async def add_key(uid: str, request: Request) -> Any:
            if (bad := guard(request, uid)) is not None:
                return bad
            body = await request.json()
            if body["instance_id"] not in cr.accounts.get(uid, {}):
                return JSONResponse(
                    {"code": "NO_ACCOUNT", "message": "还没有账号"}, status_code=409
                )
            if cr.reject_add:
                return JSONResponse(
                    {"code": cr.reject_add, "message": "这把公钥已经挂在 @x 上"}, status_code=409
                )
            for kid, k in cr.keys.items():
                if k["key"] == body["public_key"] and k["subject"] == uid:
                    return JSONResponse(
                        {"remote_key_id": kid, "title": k["title"], "fingerprint": None},
                        status_code=201,
                    )
            cr.next_id += 1
            kid = str(cr.next_id)
            cr.keys[kid] = {
                "subject": uid,
                "instance": body["instance_id"],
                "key": body["public_key"],
                "title": body["title"],
            }
            return JSONResponse(
                {"remote_key_id": kid, "title": body["title"], "fingerprint": None}, status_code=201
            )

        @app.delete("/internal/v1/subjects/{uid}/keys/{kid}")
        async def delete_key(uid: str, kid: str, request: Request, instance_id: str) -> Any:
            if (bad := guard(request, uid)) is not None:
                return bad
            cr.keys.pop(kid, None)
            return Response(status_code=204)

        return app


@pytest.fixture
def scanner(monkeypatch: pytest.MonkeyPatch) -> FakeScanner:
    fake = FakeScanner()
    fake.hosts[HOST] = [_host_line(HOST)]
    fake.hosts["git.other.test"] = [_host_line("git.other.test")]
    monkeypatch.setattr(
        HostKeyScanner,
        "scan",
        lambda self, ep, *, allow_private=False: fake.scan(ep, allow_private=allow_private),
    )
    return fake


@pytest.fixture
def coderepo(monkeypatch: pytest.MonkeyPatch, fake_user_center: FakeUC) -> Iterator[FakeCodeRepo]:
    fake = FakeCodeRepo(fake_user_center)
    fake.instances = [
        {
            "instance_id": INSTANCE,
            "name": "公司 GitLab",
            "kind": "gitlab",
            "base_url": f"https://{HOST}",
            "ssh_endpoint": f"{HOST}:22",
            "can_create": True,
            "can_manage_keys": True,
            "healthy": True,
        }
    ]
    monkeypatch.setattr(get_settings(), "coderepo_url", "http://coderepo", raising=False)
    monkeypatch.setattr(CodeRepoClient, "default_transport", httpx.ASGITransport(app=fake.app()))
    yield fake


@pytest.fixture
async def app() -> AsyncIterator[Any]:
    yield create_app()


def _client(app: Any, uid: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://t",
        headers={"X-Uid": uid, "X-Caller-App": "gateway"},
    )


SITE = {"source": "coderepo", "ref": INSTANCE}


async def _key(c: httpx.AsyncClient, owner: str = "me", **body: Any) -> httpx.Response:
    body = {"kind": "ssh", "generate": True, "sites": [SITE], "name": "公司 GitLab"} | body
    return await c.post(f"/v1/credentials?owner={owner}", json=body)


async def _registrations() -> list[KeyRegistration]:
    async with get_sessionmaker()() as s:
        return list((await s.scalars(select(KeyRegistration))).all())


async def test_not_connected_hides_repo_accounts(app: Any, fake_user_center: FakeUC) -> None:
    li = fake_user_center.add("li", ["chat:use"])
    async with _client(app, li) as c:
        r = await c.get("/v1/credentials/repo-accounts?owner=me")
        assert r.status_code == 200, r.text
        assert r.json() == {"enabled": False, "instances": [], "accounts": [], "error": None}


async def test_person_registers_key_and_it_follows_the_key(
    app: Any, scanner: FakeScanner, coderepo: FakeCodeRepo, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use"])
    coderepo.accounts[li] = {INSTANCE: "li.gong"}
    async with _client(app, li) as c:
        overview = (await c.get("/v1/credentials/repo-accounts?owner=me")).json()
        assert overview["enabled"] is True
        assert [(a["instance_name"], a["username"]) for a in overview["accounts"]] == [
            ("公司 GitLab", "li.gong")
        ]
        assert overview["instances"][0]["ssh_endpoint"] == f"{HOST}:22"
        sites = (await c.get("/v1/credential-sites")).json()["data"]
        assert {**SITE, "ssh": HOST, "can_manage_keys": True}.items() <= next(
            s for s in sites if s["ref"] == INSTANCE
        ).items()

        key = (await _key(c)).json()
        assert key["sites"][0]["name"] == "公司 GitLab"
        assert scanner.calls == [(HOST, True)], "coderepo 的实例是管理员接的，可以在内网"
        r = await c.post(
            f"/v1/credentials/{key['id']}/registrations", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 201, r.text
        reg = r.json()
        assert (reg["state"], reg["username"], reg["version"]) == ("registered", "li.gong", 1)
        [(kid, remote)] = coderepo.keys.items()
        assert remote["key"] == key["public_key"] and remote["title"] == "Atlas · 公司 GitLab"
        assert coderepo.seen[-1]["x-uid"] == li
        again = await c.post(
            f"/v1/credentials/{key['id']}/registrations", json={"instance_id": INSTANCE}
        )
        assert again.json()["id"] == reg["id"] and len(coderepo.keys) == 1
        listed = (await c.get("/v1/credentials?owner=me")).json()["data"][0]
        assert [r["state"] for r in listed["registrations"]] == ["registered"]

        rotated = (await c.post(f"/v1/credentials/{key['id']}/rotate")).json()
        assert [(r["version"], r["state"]) for r in rotated["registrations"]] == [(2, "registered")]
        assert kid not in coderepo.keys
        assert [k["key"] for k in coderepo.keys.values()] == [rotated["public_key"]]

        assert (await c.delete(f"/v1/credentials/{key['id']}")).status_code == 204
        assert coderepo.keys == {} and await _registrations() == []

        pasted = await _key(c, name="笔记本", register=[INSTANCE])
        assert pasted.status_code == 201, pasted.text
        assert [r["state"] for r in pasted.json()["registrations"]] == ["registered"]


async def test_register_rules(
    app: Any, scanner: FakeScanner, coderepo: FakeCodeRepo, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use"])
    async with _client(app, li) as c:
        other = (await _key(c, sites=[{"source": "custom", "ref": "git.other.test"}])).json()
        r = await c.post(
            f"/v1/credentials/{other['id']}/registrations", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 409 and "没有用于" in r.json()["message"]
        key = (await _key(c)).json()
        r = await c.post(
            f"/v1/credentials/{key['id']}/registrations", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 409 and "还没有" in r.json()["message"]
        coderepo.accounts[li] = {INSTANCE: "li.gong"}
        coderepo.reject_add = "KEY_TAKEN"
        r = await c.post(
            f"/v1/credentials/{key['id']}/registrations", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 201
        assert r.json()["state"] == "failed" and "已经挂在" in r.json()["error"]
        coderepo.reject_add = None
        r = await c.post(f"/v1/credentials/{key['id']}/registrations/{r.json()['id']}/retry")
        assert r.json()["state"] == "registered"
        r = await c.delete(f"/v1/credentials/{key['id']}/registrations/{r.json()['id']}")
        assert r.status_code == 204 and coderepo.keys == {}
        assert len((await c.get("/v1/credentials?owner=me")).json()["data"]) == 2
        env = (
            await c.post(
                "/v1/credentials?owner=me", json={"kind": "env", "name": "A_B", "secret": "v"}
            )
        ).json()
        r = await c.post(
            f"/v1/credentials/{env['id']}/registrations", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 409
        zhou = fake_user_center.add("zhou", ["chat:use"])
        async with _client(app, zhou) as other_c:
            r = await other_c.post(
                f"/v1/credentials/{key['id']}/registrations", json={"instance_id": INSTANCE}
            )
            assert r.status_code == 404


async def test_several_instances_are_checked_together_before_registering(
    app: Any, scanner: FakeScanner, coderepo: FakeCodeRepo, fake_user_center: FakeUC
) -> None:
    second = INSTANCE[:-1] + "2"
    coderepo.instances.append(
        coderepo.instances[0]
        | {"instance_id": second, "name": "外部 Gitea", "ssh_endpoint": "git.other.test:22"}
    )
    both = {"sites": [SITE, {"source": "coderepo", "ref": second}], "register": [INSTANCE, second]}
    li = fake_user_center.add("li", ["chat:use"])
    coderepo.accounts[li] = {INSTANCE: "li.gong"}
    async with _client(app, li) as c:
        r = await _key(c, **both)
        assert r.status_code == 409 and "外部 Gitea" in r.json()["message"]
        assert coderepo.keys == {} and await _registrations() == []
        assert (await c.get("/v1/credentials?owner=me")).json()["data"] == []

        coderepo.accounts[li][second] = "li"
        coderepo.calls.clear()
        r = await _key(c, **both)
        assert r.status_code == 201, r.text
        assert {(x["instance_id"], x["username"]) for x in r.json()["registrations"]} == {
            (INSTANCE, "li.gong"),
            (second, "li"),
        }
        assert coderepo.calls.count("GET accounts") == 1
        assert coderepo.calls.count("POST keys") == 2

        assert (await _key(c, sites=[{"source": "custom", "ref": "git.other.test:22"}])).is_error
        coderepo.calls.clear()
        [row] = (await c.get("/v1/credentials?owner=me")).json()["data"]
        assert [s["name"] for s in row["sites"]] == ["公司 GitLab", "外部 Gitea"]
        assert coderepo.calls == ["GET instances"]
        coderepo.down = True
        coderepo.calls.clear()
        [row] = (await c.get("/v1/credentials?owner=me")).json()["data"]
        assert [s["ref"] for s in row["sites"]] == [INSTANCE, second]
        assert coderepo.calls == ["GET instances"]


async def test_unreachable_delete_is_swept_later(
    app: Any, scanner: FakeScanner, coderepo: FakeCodeRepo, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use"])
    coderepo.accounts[li] = {INSTANCE: "li.gong"}
    async with _client(app, li) as c:
        key = (await _key(c, register=[INSTANCE])).json()
        coderepo.down = True
        assert (await c.delete(f"/v1/credentials/{key['id']}")).status_code == 204
        [row] = await _registrations()
        assert row.state == "delete_pending" and len(coderepo.keys) == 1
    coderepo.down = False
    coderepo.seen.clear()
    assert await sweep_pending(get_settings(), get_sessionmaker()) == (1, 0)
    assert coderepo.keys == {} and await _registrations() == []
    assert coderepo.seen[-1]["x-uid"] == li and coderepo.seen[-1]["x-tenant-id"]


async def test_owner_creates_account_for_digital_employee(
    app: Any, scanner: FakeScanner, coderepo: FakeCodeRepo, fake_user_center: FakeUC
) -> None:
    fake = fake_user_center
    li = fake.add("li", ["chat:use", "agent:create"])
    zhou = fake.add("zhou", ["chat:use"])
    async with _client(app, li) as c, _client(app, zhou) as user:
        r = await c.post(
            "/v1/agents",
            json={
                "slug": f"a-{uuid4().hex[:8]}",
                "name": "代码审查助手",
                "spec": SPEC,
                "auth_subject": "agent",
            },
        )
        assert r.status_code == 201, r.text
        agent = r.json()["id"]
        de = next(iter(fake.digital))
        fake.share("AtlasAgent", agent, zhou, "WRITE")
        owner = f"agent:{agent}"

        r = await c.post(
            f"/v1/credentials/repo-accounts?owner={owner}",
            json={"instance_id": INSTANCE, "username": "atlas-code-review"},
        )
        assert r.status_code == 201, r.text
        out = r.json()
        assert (
            out["account"]["username"] == "atlas-code-review" and out["account"]["external"] is True
        )
        cred = out["credential"]
        assert cred["sites"][0]["source"] == "coderepo" and cred["sites"][0]["ref"] == INSTANCE
        assert cred["repo"] is True
        assert cred["name"] == "公司 GitLab · @atlas-code-review"
        assert cred["public_key"].endswith("Atlas · 代码审查助手")
        assert out["registration"]["state"] == "registered"
        [remote] = coderepo.keys.values()
        assert remote["subject"] == de and remote["key"] == cred["public_key"]
        listed = (await c.get(f"/v1/credentials/repo-accounts?owner={owner}")).json()
        assert [a["username"] for a in listed["accounts"]] == ["atlas-code-review"]
        assert len((await c.get(f"/v1/credentials?owner={owner}")).json()["data"]) == 1

        r = await c.post(
            f"/v1/credentials/repo-accounts?owner={owner}", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 409 and "已经有账号" in r.json()["message"]
        r = await user.post(
            f"/v1/credentials/repo-accounts?owner={owner}", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 403
        r = await c.post("/v1/credentials/repo-accounts?owner=me", json={"instance_id": INSTANCE})
        assert r.status_code == 400

        assert (await c.delete(f"/v1/agents/{agent}")).status_code == 200
        assert coderepo.keys == {} and await _registrations() == []


async def test_repo_down_does_not_break_credentials_page(
    app: Any, coderepo: FakeCodeRepo, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use"])
    coderepo.down = True
    async with _client(app, li) as c:
        r = await c.get("/v1/credentials/repo-accounts?owner=me")
        assert r.status_code == 200
        assert r.json()["enabled"] is True and r.json()["accounts"] == [] and r.json()["error"]
        assert (await c.get("/v1/credentials?owner=me")).status_code == 200
        sites = await c.get("/v1/credential-sites")
        assert sites.status_code == 200 and sites.json()["error"]


GIT_HOST = "git.platform.test"


async def _turn(thread: Any) -> TurnCredentials:
    git = make_client(get_settings())
    return await CredentialDelivery(get_sessionmaker(), git=git).for_turn(thread)


def _git_auth(turn: TurnCredentials) -> list[tuple[tuple[str, ...], tuple[str, ...], str]]:
    return [
        (b.hosts, b.paths, base64.b64decode(b.secret.get_secret_value()).decode())
        for b in turn.egress
        if GIT_HOST in b.hosts
    ]


async def test_each_kind_of_agent_uses_its_own_git_token(
    app: Any, coderepo: FakeCodeRepo, fake_user_center: FakeUC
) -> None:
    li = fake_user_center.add("li", ["chat:use", "agent:create"])
    async with _client(app, li) as c:
        personal = await _thread(c)
        digital = await _thread(c, agent_subject="agent")
    bot = str(digital.owner_uuid)
    assert str(personal.owner_uuid) == li and bot in fake_user_center.digital
    coderepo.git = {li: "demo_token_of_li", bot: "demo_token_of_bot"}

    turn = await _turn(personal)
    assert _git_auth(turn) == [((GIT_HOST,), ("/xinghe/*",), f"xinghe-{li[-4:]}:demo_token_of_li")]
    [binding] = [b for b in turn.egress if GIT_HOST in b.hosts]
    assert binding.binding_json()["match"] == {"hosts": [GIT_HOST], "paths": ["/xinghe/*"]}
    assert "demo_token_of_li" not in repr(turn)
    hint = turn.hint(egress=True, masked=True) or ""
    assert f"https://{GIT_HOST}/xinghe/" in hint and "demo_token_of_li" not in hint
    assert turn.hint(egress=False, masked=True) is None

    assert _git_auth(await _turn(digital)) == [
        ((GIT_HOST,), ("/xinghe/*",), f"xinghe-{bot[-4:]}:demo_token_of_bot")
    ]


async def test_a_credential_the_user_added_wins_over_the_platform_one(
    app: Any, coderepo: FakeCodeRepo, fake_user_center: FakeUC, scanner: FakeScanner
) -> None:
    li = fake_user_center.add("li", ["chat:use", "agent:create"])
    coderepo.git = {li: "demo_token_of_li"}
    async with _client(app, li) as c:
        r = await _add(c, kind="token", name="我的", sites=[H(GIT_HOST)], secret="demo_mine")
        assert r.is_success, r.text
        turn = await _turn(await _thread(c))
    [binding] = turn.egress
    assert binding.hosts == (GIT_HOST,) and binding.paths == ()
    assert binding.secret.get_secret_value() == "demo_mine"


@pytest.mark.parametrize("why", ["down", "not_opened", "plain_http"])
async def test_other_credentials_still_arrive_without_a_git_token(
    app: Any, coderepo: FakeCodeRepo, fake_user_center: FakeUC, scanner: FakeScanner, why: str
) -> None:
    li = fake_user_center.add("li", ["chat:use", "agent:create"])
    async with _client(app, li) as c:
        await _add(c, kind="env", name="GIT_AUTHOR_NAME", secret="李四")
        thread = await _thread(c)
    if why == "down":
        coderepo.down = True
    if why == "plain_http":
        coderepo.git, coderepo.git_url = {li: "demo_token_of_li"}, f"http://{GIT_HOST}"
    turn = await _turn(thread)
    assert turn.egress == () and set(turn.env.vars) == {"GIT_AUTHOR_NAME"}
