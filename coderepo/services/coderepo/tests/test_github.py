"""GitHub 组织（组织安装的 App）：JWT 换安装令牌、邀请进组织、做不到的如实说明。"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any

from atlas_coderepo.instances.adapters.github import app_jwt
from conftest import Env
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

ORG = "company-org"


def _pem(key: rsa.RSAPrivateKey) -> str:
    return key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def test_app_jwt_is_rs256_signed() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    token = app_jwt(12345, _pem(key), now=1_000_000)
    header, payload, sig = token.split(".")
    assert json.loads(_b64d(header)) == {"alg": "RS256", "typ": "JWT"}
    claims = json.loads(_b64d(payload))
    assert claims == {"iat": 999_940, "exp": 1_000_480, "iss": "12345"}
    key.public_key().verify(
        _b64d(sig), f"{header}.{payload}".encode(), padding.PKCS1v15(), hashes.SHA256()
    )


@dataclass
class FakeGitHub:
    key: rsa.RSAPrivateKey
    members: dict[str, int] = field(default_factory=lambda: {"zhoujx-dev": 501})
    users: dict[str, int] = field(
        default_factory=lambda: {"zhoujx-dev": 501, "ligong88": 502, "company-release-bot": 503}
    )
    invitations: set[str] = field(default_factory=set)
    collaborators: dict[str, str] = field(default_factory=lambda: {"zhoujx-dev": "admin"})
    permissions: dict[str, str] = field(
        default_factory=lambda: {"members": "write", "administration": "write", "metadata": "read"}
    )

    def login_of(self, uid: int) -> str | None:
        return next((k for k, v in self.users.items() if v == uid), None)

    def app(self) -> FastAPI:
        app = FastAPI()
        gh = self

        def jwt_ok(request: Request) -> bool:
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            header, payload, sig = token.split(".")
            try:
                gh.key.public_key().verify(
                    _b64d(sig), f"{header}.{payload}".encode(), padding.PKCS1v15(), hashes.SHA256()
                )
            except Exception:
                return False
            return True

        def token_ok(request: Request) -> bool:
            return request.headers.get("authorization") == "Bearer ghs_install"

        @app.get("/app/installations/77")
        async def installation(request: Request) -> Any:
            if not jwt_ok(request):
                return JSONResponse({"message": "Bad credentials"}, status_code=401)
            return {
                "id": 77,
                "app_slug": "atlas-coderepo",
                "account": {"login": ORG},
                "permissions": gh.permissions,
            }

        @app.post("/app/installations/77/access_tokens")
        async def access_token(request: Request) -> Any:
            if not jwt_ok(request):
                return JSONResponse({"message": "Bad credentials"}, status_code=401)
            return JSONResponse(
                {"token": "ghs_install", "expires_at": "2099-01-01T00:00:00Z"}, status_code=201
            )

        @app.get("/users/{login}")
        async def user_by_login(login: str, request: Request) -> Any:
            assert token_ok(request)
            if login not in gh.users:
                return JSONResponse({"message": "Not Found"}, status_code=404)
            return {"id": gh.users[login], "login": login}

        @app.get("/user/{uid}")
        async def user_by_id(uid: int, request: Request) -> Any:
            assert token_ok(request)
            login = gh.login_of(uid)
            if login is None:
                return JSONResponse({"message": "Not Found"}, status_code=404)
            return {"id": uid, "login": login, "name": login, "email": None}

        @app.post(f"/orgs/{ORG}/invitations")
        async def invite(request: Request) -> Any:
            assert token_ok(request)
            body = await request.json()
            login = gh.login_of(body["invitee_id"])
            assert login is not None
            gh.invitations.add(login)
            return JSONResponse({"id": 1, "login": login}, status_code=201)

        @app.get(f"/orgs/{ORG}/memberships/{{login}}")
        async def membership(login: str, request: Request) -> Any:
            assert token_ok(request)
            if login in gh.members:
                return {"state": "active", "role": "member"}
            if login in gh.invitations:
                return {"state": "pending", "role": "member"}
            return JSONResponse({"message": "Not Found"}, status_code=404)

        @app.get(f"/orgs/{ORG}/members")
        async def members(request: Request) -> Any:
            assert token_ok(request)
            if int(request.query_params.get("page", 1)) > 1:
                return []
            return [{"id": v, "login": k} for k, v in gh.members.items()]

        @app.get(f"/orgs/{ORG}/repos")
        async def repos(request: Request) -> Any:
            assert token_ok(request)
            return [
                {
                    "id": 9001,
                    "full_name": f"{ORG}/atlas-sdk",
                    "name": "atlas-sdk",
                    "description": "开源 SDK",
                    "html_url": f"https://github.com/{ORG}/atlas-sdk",
                }
            ]

        return app


async def _connect(env: Env, gh: FakeGitHub) -> str:
    env.hosts.add("api.github.com", gh.app())
    r = await env.http.post(
        "/v1/instances",
        json={
            "kind": "github",
            "base_url": f"https://github.com/{ORG}",
            "secret": _pem(gh.key),
            "github_app_id": 12345,
            "github_installation_id": 77,
        },
        headers=env.as_(env.admin),
    )
    assert r.status_code == 201, r.text
    inst = r.json()
    assert inst["name"] == f"GitHub · {ORG}"
    assert inst["credential_hint"] == "App atlas-coderepo · 安装 77"
    caps = {c["key"]: c for c in inst["capabilities"]}
    assert caps["create_user"]["supported"] is False
    assert "邀请" in caps["create_user"]["reason"]
    return str(inst["instance_uuid"])


async def test_missing_app_permission_blocks_connect(env: Env) -> None:
    gh = FakeGitHub(rsa.generate_private_key(public_exponent=65537, key_size=2048))
    gh.permissions = {"metadata": "read"}
    env.hosts.add("api.github.com", gh.app())
    r = await env.http.post(
        "/v1/instances/test",
        json={
            "kind": "github",
            "base_url": f"https://github.com/{ORG}",
            "secret": _pem(gh.key),
            "github_app_id": 12345,
            "github_installation_id": 77,
        },
        headers=env.as_(env.admin),
    )
    assert r.status_code == 200, r.text
    assert any("members" in p for p in r.json()["problems"])


async def test_invite_then_accept_on_next_look(env: Env) -> None:
    gh = FakeGitHub(rsa.generate_private_key(public_exponent=65537, key_size=2048))
    iid = await _connect(env, gh)
    h = env.as_(env.admin)
    # 不能建账号：如实说明
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhao.uid}/account", json={}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "NOT_SUPPORTED"
    # 邀请对方已有的账号
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhao.uid}/account/invite",
        json={"username": "@ligong88"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "invited" and r.json()["username"] == "ligong88"
    # 对方接受了：再看这个账号时向 GitHub 查一次，改成已关联
    gh.members["ligong88"] = 502
    detail = (await env.http.get(f"/v1/instances/{iid}/members/{env.zhao.uid}", headers=h)).json()
    assert detail["account"]["state"] == "linked"
    assert detail["keys"] is None, "GitHub 不能代管公钥"
    # 已经是组织成员的：邀请直接算已关联
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhou.uid}/account/invite",
        json={"username": "zhoujx-dev"},
        headers=h,
    )
    assert r.json()["state"] == "linked"


async def test_github_cannot_filter_projects_by_user(env: Env) -> None:
    gh = FakeGitHub(rsa.generate_private_key(public_exponent=65537, key_size=2048))
    iid = await _connect(env, gh)
    await env.link(iid, env.zhou, 501)
    out = (await env.http.get(f"/v1/instances/{iid}/projects", headers=env.as_(env.zhou))).json()
    assert out["items"] == [] and "GitHub 不能按你的身份筛出项目" in out["notice"]
    out = (await env.http.get(f"/v1/instances/{iid}/projects", headers=env.as_(env.admin))).json()
    assert [p["path"] for p in out["items"]] == [f"{ORG}/atlas-sdk"]
    # 离职处理：GitHub 不能停用，如实标「跳过」
    r = await env.http.post(f"/v1/members/{env.zhou.uid}/offboard", headers=env.as_(env.admin))
    [res] = r.json()
    assert res["outcome"] == "skipped" and "移出组织" in res["reason"]
