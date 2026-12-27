from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest
from conftest import Env
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

HOST = "git.test.local"


@dataclass
class FakeGitea:
    users: dict[str, dict[str, Any]] = field(default_factory=dict)
    keys: dict[int, dict[str, Any]] = field(default_factory=dict)
    created: list[dict[str, Any]] = field(default_factory=list)
    next_id: int = 100
    taken_status: int = 422
    token: str = "gitea-admin-77aa"

    def __post_init__(self) -> None:
        self.users["admin"] = {
            "id": 1,
            "login": "admin",
            "email": "admin@company.com",
            "is_admin": True,
        }

    def by_id(self, uid: int) -> dict[str, Any] | None:
        return next((u for u in self.users.values() if u["id"] == uid), None)

    def app(self) -> FastAPI:
        app = FastAPI()
        gt = self

        def ok(request: Request) -> bool:
            return request.headers.get("authorization") == f"token {gt.token}"

        @app.get("/api/v1/version")
        async def version(request: Request) -> Any:
            return {"version": "1.22.3"} if ok(request) else JSONResponse({}, status_code=401)

        @app.get("/api/v1/user")
        async def me(request: Request) -> Any:
            return gt.users["admin"] if ok(request) else JSONResponse({}, status_code=401)

        @app.get("/api/v1/repos/search")
        async def search(request: Request) -> Any:
            return {
                "ok": True,
                "data": [
                    {
                        "id": 5,
                        "full_name": "test/sandbox-images",
                        "ssh_url": f"git@{HOST}:test/sandbox-images.git",
                    }
                ],
            }

        @app.get("/api/v1/users/search")
        async def user_search(request: Request, uid: int) -> Any:
            if not ok(request):
                return JSONResponse({"message": "invalid token"}, status_code=401)
            u = gt.by_id(uid)
            return {"ok": True, "data": [u] if u else []}

        @app.post("/api/v1/admin/users")
        async def create(request: Request) -> Any:
            body = await request.json()
            if body["username"] in gt.users:
                return JSONResponse(
                    {"message": "user already exists [name: x]"}, status_code=gt.taken_status
                )
            if any(u["email"] == body["email"] for u in gt.users.values()):
                return JSONResponse(
                    {"message": "e-mail already in use [email: x]"}, status_code=gt.taken_status
                )
            gt.next_id += 1
            u = {
                "id": gt.next_id,
                "login": body["username"],
                "email": body["email"],
                "full_name": body["full_name"],
                "restricted": body["restricted"],
                "prohibit_login": False,
            }
            gt.users[body["username"]] = u
            gt.created.append(body)
            return JSONResponse(u, status_code=201)

        @app.patch("/api/v1/admin/users/{login}")
        async def edit(login: str, request: Request) -> Any:
            body = await request.json()
            assert body["login_name"] == login
            gt.users[login]["prohibit_login"] = body["prohibit_login"]
            return gt.users[login]

        @app.get("/api/v1/users/{login}/keys")
        async def list_keys(login: str, request: Request) -> Any:
            uid = gt.users[login]["id"]
            return [k for k in gt.keys.values() if k["uid"] == uid]

        @app.post("/api/v1/admin/users/{login}/keys")
        async def add_key(login: str, request: Request) -> Any:
            body = await request.json()
            gt.next_id += 1
            k = {
                "id": gt.next_id,
                "uid": gt.users[login]["id"],
                "title": body["title"],
                "key": body["key"],
            }
            gt.keys[gt.next_id] = k
            return JSONResponse(k, status_code=201)

        return app


async def test_gitea_agent_account_key_and_block(env: Env, ed25519: str) -> None:
    gt = FakeGitea()
    env.hosts.add(HOST, gt.app())
    r = await env.http.post(
        "/v1/instances",
        json={
            "kind": "gitea",
            "name": "测试 Gitea",
            "base_url": f"https://{HOST}",
            "secret": "gitea-admin-77aa",
            "agent_mail_domain": "noreply.company.com",
        },
        headers=env.as_(env.admin),
    )
    assert r.status_code == 201, r.text
    inst = r.json()
    iid = inst["instance_uuid"]
    assert inst["ssh_endpoint"] == f"{HOST}:22"
    caps = {c["key"]: c["supported"] for c in inst["capabilities"]}
    assert caps["expire"] is False and caps["create_user"] is True

    r = await env.http.post(
        f"/internal/v1/subjects/{env.bot.uid}/accounts",
        json={"instance_id": iid},
        headers=env.atlas(env.zhou),
    )
    assert r.status_code == 201, r.text
    body = gt.created[-1]
    assert body["username"] == "atlas-d-review"
    assert body["restricted"] is True and body["must_change_password"] is False
    assert len(body["password"]) >= 24

    r = await env.http.post(
        f"/internal/v1/subjects/{env.bot.uid}/keys",
        json={"instance_id": iid, "public_key": ed25519, "title": "Atlas · 代码审查助手"},
        headers=env.atlas(env.zhou),
    )
    assert r.status_code == 201, r.text
    assert gt.keys[int(r.json()["remote_key_id"])]["uid"] == gt.users["atlas-d-review"]["id"]

    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.bot.uid}/account/block", headers=env.as_(env.admin)
    )
    assert r.status_code == 204
    assert gt.users["atlas-d-review"]["prohibit_login"] is True


async def _connect(env: Env, gt: FakeGitea) -> str:
    env.hosts.add(HOST, gt.app())
    r = await env.http.post(
        "/v1/instances",
        json={
            "kind": "gitea",
            "name": "测试 Gitea",
            "base_url": f"https://{HOST}",
            "secret": "gitea-admin-77aa",
            "agent_mail_domain": "noreply.company.com",
        },
        headers=env.as_(env.admin),
    )
    assert r.status_code == 201, r.text
    return str(r.json()["instance_uuid"])


@pytest.mark.parametrize("status", [409, 422])
async def test_taken_username_gets_a_number(env: Env, status: int) -> None:
    gt = FakeGitea(taken_status=status)
    gt.users["zhou.jx"] = {"id": 7, "login": "zhou.jx", "email": "someone@company.com"}
    iid = await _connect(env, gt)
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhou.uid}/account",
        json={"username": None},
        headers=env.as_(env.admin),
    )
    assert r.status_code == 201, r.text
    assert r.json()["username"] == "zhou.jx2"


@pytest.mark.parametrize("status", [409, 422])
async def test_taken_email_asks_to_link(env: Env, status: int) -> None:
    gt = FakeGitea(taken_status=status)
    gt.users["zhou"] = {"id": 7, "login": "zhou", "email": "zhou.jx@company.com"}
    iid = await _connect(env, gt)
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhou.uid}/account",
        json={"username": None},
        headers=env.as_(env.admin),
    )
    assert r.status_code == 409, r.text
    assert r.json()["code"] == "EMAIL_TAKEN"


async def test_member_page_says_the_instance_is_unreachable(env: Env) -> None:
    gt = FakeGitea()
    iid = await _connect(env, gt)
    base = f"/v1/instances/{iid}/members/{env.zhou.uid}"
    r = await env.http.post(f"{base}/account", json={"username": None}, headers=env.as_(env.admin))
    assert r.status_code == 201, r.text
    detail = (await env.http.get(base, headers=env.as_(env.admin))).json()
    assert detail["unreachable"] is False
    assert detail["keys"] == []

    gt.token = "changed"
    detail = (await env.http.get(base, headers=env.as_(env.admin))).json()
    assert detail["unreachable"] is True
    assert detail["keys"] is None
    assert detail["error"]
