"""凭据 · 代码仓库账号（c4-model/agent/credentials/code-credentials-repo.html）。

    账号      每次现问 coderepo；没接入时 enabled=false
    建账号    一键为数字员工建外部用户 → 生成这台主机的 SSH 密钥 → 登记公钥（公钥 id 记在 Atlas）
    登记      密钥用于的网站里要有这个实例；添加时可以一起登记；失败只记在登记上，能重试
    跟着走    换新的一对：先登记新的再删旧的；删密钥、归档智能体：按公钥 id 删；连不上标待删除，
             维护任务补删

coderepo 是进程内的替身（按它内部接口的契约回答，也像它一样判「本人、数字员工的所有者」）；
取主机公钥换成假的（同 test_credential_store.py）；KMS 是 conftest 的 LocalKms。
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import httpx
import pytest
from atlas_agent.config import get_settings
from atlas_agent.credentials.repo import CodeRepoClient, sweep_pending
from atlas_agent.credentials.sites.scanner import HostKeyScanner
from atlas_agent.db.models import CredentialRepoKey
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.main import create_app
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select

from tests.fake_uc import FakeUC
from tests.test_credential_store import FakeScanner, _host_line

HOST = "gitlab.test"
INSTANCE = "01a2c0de-0000-7000-8000-000000000001"
SPEC = {"system_prompt": "p", "model": {"model": "claude-opus-5"}, "tool_names": []}


@dataclass
class FakeCodeRepo:
    uc: FakeUC
    instances: list[dict[str, Any]] = field(default_factory=list)
    #: 主体 uid → {实例 id: 用户名}
    accounts: dict[str, dict[str, str]] = field(default_factory=dict)
    #: 公钥 id → {subject, instance, key, title}
    keys: dict[str, dict[str, Any]] = field(default_factory=dict)
    down: bool = False
    #: 加公钥时回这个错误码（模拟实例拒绝）
    reject_add: str | None = None
    seen: list[dict[str, str | None]] = field(default_factory=list)
    #: 每次请求的「方法 最后一段路径」：数调了几次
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
async def app(clean_db: None) -> AsyncIterator[Any]:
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


async def _registrations() -> list[CredentialRepoKey]:
    async with get_sessionmaker()() as s:
        return list((await s.scalars(select(CredentialRepoKey))).all())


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
        # 可选网站里有 coderepo 的实例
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
        # 操作人写进请求头：coderepo 自己判「本人」
        assert coderepo.seen[-1]["x-uid"] == li
        # 再登记一次：已经登记过就原样返回
        again = await c.post(
            f"/v1/credentials/{key['id']}/registrations", json={"instance_id": INSTANCE}
        )
        assert again.json()["id"] == reg["id"] and len(coderepo.keys) == 1
        listed = (await c.get("/v1/credentials?owner=me")).json()["data"][0]
        assert [r["state"] for r in listed["registrations"]] == ["registered"]

        # 换新的一对：先登记新的，再删旧的
        rotated = (await c.post(f"/v1/credentials/{key['id']}/rotate")).json()
        assert [(r["version"], r["state"]) for r in rotated["registrations"]] == [(2, "registered")]
        assert kid not in coderepo.keys
        assert [k["key"] for k in coderepo.keys.values()] == [rotated["public_key"]]

        # 删密钥：实例上的公钥一起删
        assert (await c.delete(f"/v1/credentials/{key['id']}")).status_code == 204
        assert coderepo.keys == {} and await _registrations() == []

        # 添加时就勾「同时登记」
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
        assert r.status_code == 409 and "没有用于" in r.json()["error"]["message"]
        key = (await _key(c)).json()
        # 没有账号：先关联或创建
        r = await c.post(
            f"/v1/credentials/{key['id']}/registrations", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 409 and "还没有" in r.json()["error"]["message"]
        # 实例拒绝：只记在登记上，能重试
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
        # 撤销登记：密钥还在，实例上的公钥删掉
        r = await c.delete(f"/v1/credentials/{key['id']}/registrations/{r.json()['id']}")
        assert r.status_code == 204 and coderepo.keys == {}
        assert len((await c.get("/v1/credentials?owner=me")).json()["data"]) == 2
        # 只有 SSH 密钥能登记；别人的密钥看不到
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
    """同时登记到几个实例：实例、账号各问一次；有一个不行就都不登记，不留下没人管的公钥。"""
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
        assert r.status_code == 409 and "外部 Gitea" in r.json()["error"]["message"]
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

        # 列表：凭据、网站再多，也只问一次有哪些实例
        assert (await _key(c, sites=[{"source": "custom", "ref": "git.other.test:22"}])).is_error
        coderepo.calls.clear()
        [row] = (await c.get("/v1/credentials?owner=me")).json()["data"]
        assert [s["name"] for s in row["sites"]] == ["公司 GitLab", "外部 Gitea"]
        assert coderepo.calls == ["GET instances"]
        # 连不上：也只等一次，网站显示编号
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
        # coderepo 连不上：凭据照常删掉，登记标「待删除」
        assert (await c.delete(f"/v1/credentials/{key['id']}")).status_code == 204
        [row] = await _registrations()
        assert row.state == "delete_pending" and len(coderepo.keys) == 1
    # 维护任务补删：以最近一次操作人的身份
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
        # 数字员工这台主机的 SSH 密钥是这次生成的（标「代码仓库」），公钥登记到了它的账号上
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

        # 再建一次：coderepo 的原因原样带回
        r = await c.post(
            f"/v1/credentials/repo-accounts?owner={owner}", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 409 and "已经有账号" in r.json()["error"]["message"]
        # 能改不够：数字员工的凭据归智能体的所有者
        r = await user.post(
            f"/v1/credentials/repo-accounts?owner={owner}", json={"instance_id": INSTANCE}
        )
        assert r.status_code == 403
        # 人的账号要找代码仓库管理员建
        r = await c.post("/v1/credentials/repo-accounts?owner=me", json={"instance_id": INSTANCE})
        assert r.status_code == 400

        # 归档智能体：登记到账号上的公钥一起删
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
