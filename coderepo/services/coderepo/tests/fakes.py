"""测试替身：用户中心、GitLab（进程内 ASGI），以及按主机名把请求分给它们的 httpx transport。

★ 假 GitLab 只实现本服务用到的 REST v4 接口，但行为按 GitLab 的规则来：管理员令牌、api/sudo 权限、
  /members/all 含上级群组继承和群组共享（按共享的最高角色封顶）、Sudo 头按某人身份筛项目、
  一把公钥只能挂在一个用户上。
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

TENANT = UUID("00000000-0000-0000-0000-0000000c0de1")
OTHER_TENANT = UUID("00000000-0000-0000-0000-0000000c0de2")
DATA_CODE = "CodeRepoInstance"


# ───────────────────────────── 按主机名分发


class Hosts(httpx.AsyncBaseTransport):
    """主机名 → ASGI 应用；不认识的主机当连不上（ConnectError）。"""

    def __init__(self, apps: dict[str, Any] | None = None) -> None:
        self.apps: dict[str, httpx.ASGITransport] = {}
        self.down: set[str] = set()
        for host, app in (apps or {}).items():
            self.add(host, app)

    def add(self, host: str, app: Any) -> None:
        self.apps[host] = httpx.ASGITransport(app=app)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host in self.down or host not in self.apps:
            raise httpx.ConnectError(f"连不上 {host}", request=request)
        return await self.apps[host].handle_async_request(request)


# ───────────────────────────── 假用户中心


@dataclass
class Person:
    uid: str
    name: str
    account: str
    email: str | None = None
    kind: str = "human"
    owner_uid: str | None = None
    tenant: UUID = TENANT
    status: str = "active"
    can_access: bool = True
    #: 「代码仓库实例」编码级（全部实例）的级别
    all_level: str = "NONE"
    #: 逐个实例的级别
    instances: dict[str, str] = field(default_factory=dict)
    dept_id: str | None = "d-platform"


@dataclass
class FakeUserCenter:
    people: dict[str, Person] = field(default_factory=dict)
    #: 登记过的数据对象：instance_uuid → (名称, Owner)
    registered: dict[str, tuple[str, str]] = field(default_factory=dict)
    dropped: list[str] = field(default_factory=list)
    calls: list[tuple[str, str]] = field(default_factory=list)

    def add(self, name: str, account: str, **kw: Any) -> Person:
        uid = kw.pop("uid", None) or str(uuid4())
        p = Person(uid, name, account, **kw)
        self.people[uid] = p
        return p

    def app(self) -> FastAPI:
        app = FastAPI()

        def _seen(request: Request) -> UUID:
            assert request.headers["x-caller-app"] == "coderepo"
            self.calls.append((request.method, request.url.path))
            return UUID(request.headers["x-tenant-id"])

        @app.get("/open/v1/users/{uid}/authz")
        async def authz(uid: str, request: Request) -> Any:
            tenant = _seen(request)
            p = self.people.get(uid)
            if p is None or p.tenant != tenant:
                return JSONResponse({"code": "USER_NOT_FOUND"}, status_code=404)
            return {
                "user": {
                    "id": p.uid,
                    "name": p.name,
                    "account": p.account,
                    "status": p.status,
                    "tenant_id": str(p.tenant),
                },
                "can_access": p.can_access,
                "permissions": [],
            }

        @app.post("/open/v1/data-permissions/accessible/batch")
        async def accessible(request: Request) -> Any:
            _seen(request)
            body = await request.json()
            assert body["data_codes"] == [DATA_CODE]
            people = [self.people[u] for u in body["user_ids"]]
            return {
                "users": {
                    p.uid: {DATA_CODE: {"items": p.instances, "type_permission": p.all_level}}
                    for p in people
                }
            }

        @app.get("/open/v1/users")
        async def users(
            request: Request, types: str = "human", page: int = 1, size: int = 50
        ) -> Any:
            tenant = _seen(request)
            wanted = set(types.split(","))
            rows = [
                p
                for p in self.people.values()
                if p.tenant == tenant and p.status == "active" and p.kind in wanted
            ]
            chunk = rows[(page - 1) * size : page * size]
            return {
                "total": len(rows),
                "items": [
                    {
                        "id": p.uid,
                        "user_type": p.kind,
                        "account": p.account,
                        "name": p.name,
                        "email": p.email,
                        "dept_id": p.dept_id if p.kind == "human" else None,
                        "owner_id": p.owner_uid,
                    }
                    for p in chunk
                ],
            }

        @app.post("/open/v1/users/batch")
        async def users_batch(request: Request) -> Any:
            tenant = _seen(request)
            ids = (await request.json())["ids"]
            return [
                {
                    "id": p.uid,
                    "user_type": p.kind,
                    "account": p.account,
                    "name": p.name,
                    "email": p.email,
                    "status": p.status,
                    "dept_id": p.dept_id if p.kind == "human" else None,
                    "owner_id": p.owner_uid,
                }
                for p in self.people.values()
                if p.uid in ids and p.tenant == tenant
            ]

        @app.get("/open/v1/users/{uid}")
        async def user(uid: str, request: Request) -> Any:
            tenant = _seen(request)
            p = self.people.get(uid)
            if p is None or p.tenant != tenant:
                return JSONResponse({"code": "USER_NOT_FOUND"}, status_code=404)
            return {
                "id": p.uid,
                "tenant_id": str(p.tenant),
                "user_type": p.kind,
                "account": p.account,
                "name": p.name,
                "email": p.email,
                "status": p.status,
                "dept": {"id": p.dept_id, "path": "平台部"}
                if p.dept_id and p.kind == "human"
                else None,
                "owner_id": p.owner_uid,
            }

        @app.get("/open/v1/depts/tree")
        async def depts(request: Request) -> Any:
            _seen(request)
            return [{"id": "d-platform", "parent_id": None, "name": "平台部", "leader_id": None}]

        @app.post("/open/v1/data-permissions/objects/batch")
        async def register(request: Request) -> Any:
            _seen(request)
            body = await request.json()
            assert body["data_code"] == DATA_CODE
            [obj] = body["objects"]
            owner = obj["grants"][0]
            assert owner["permission"] == "OWNER"
            self.registered[obj["data_id"]] = (obj["data_name"], owner["subject_id"])
            self.people[owner["subject_id"]].instances[obj["data_id"]] = "OWNER"
            return JSONResponse({}, status_code=201)

        @app.patch("/open/v1/data-objects")
        async def rename(request: Request) -> Any:
            _seen(request)
            body = await request.json()
            _, owner = self.registered[body["data_id"]]
            self.registered[body["data_id"]] = (body["data_name"], owner)
            return {"ok": True}

        @app.post("/open/v1/data-permissions/objects/delete")
        async def drop(request: Request) -> Any:
            _seen(request)
            for data_id in (await request.json())["data_ids"]:
                self.dropped.append(data_id)
                self.registered.pop(data_id, None)
                for p in self.people.values():
                    p.instances.pop(data_id, None)
            return {"deleted_acls": 1}

        return app


# ───────────────────────────── 假 GitLab


def fingerprint_of(key: str) -> str:
    blob = base64.b64decode(key.split()[1])
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


@dataclass
class FakeGitLab:
    host: str = "gitlab.test"
    version: str = "17.6.0"
    users: dict[int, dict[str, Any]] = field(default_factory=dict)
    keys: dict[int, dict[str, Any]] = field(default_factory=dict)
    groups: dict[int, dict[str, Any]] = field(default_factory=dict)
    projects: dict[int, dict[str, Any]] = field(default_factory=dict)
    #: (projects|groups, id) → {user_id: {access_level, expires_at}}，只有直接成员
    members: dict[tuple[str, int], dict[int, dict[str, Any]]] = field(default_factory=dict)
    #: 令牌 → {user, scopes, expires_at}
    tokens: dict[str, dict[str, Any]] = field(default_factory=dict)
    next_id: int = 1000
    calls: list[tuple[str, str]] = field(default_factory=list)

    @property
    def base_url(self) -> str:
        return f"https://{self.host}"

    # ── 造数据

    def user(self, uid: int, username: str, email: str | None = None, **kw: Any) -> dict[str, Any]:
        row = {
            "id": uid,
            "username": username,
            "name": kw.pop("name", username),
            "email": email,
            "state": kw.pop("state", "active"),
            "external": kw.pop("external", False),
            "is_admin": kw.pop("is_admin", False),
            **kw,
        }
        self.users[uid] = row
        return row

    def token(self, value: str, user: int, scopes: tuple[str, ...] = ("api", "sudo")) -> None:
        self.tokens[value] = {"user": user, "scopes": list(scopes), "expires_at": "2027-03-01"}

    def group(self, gid: int, path: str, parent: int | None = None) -> None:
        self.groups[gid] = {
            "id": gid,
            "full_path": path,
            "name": path.rsplit("/", 1)[-1],
            "parent_id": parent,
            "shared_with_groups": [],
        }

    def project(
        self, pid: int, path: str, namespace: int, shared: list[tuple[int, int]] | None = None
    ) -> None:
        ns = self.groups[namespace]
        self.projects[pid] = {
            "id": pid,
            "path_with_namespace": path,
            "name": path.rsplit("/", 1)[-1],
            "description": f"{path} 的描述",
            "web_url": f"{self.base_url}/{path}",
            "ssh_url_to_repo": f"git@{self.host}:{path}.git",
            "namespace": {"id": ns["id"], "kind": "group", "full_path": ns["full_path"]},
            "shared_with_groups": [
                {
                    "group_id": g,
                    "group_full_path": self.groups[g]["full_path"],
                    "group_access_level": level,
                }
                for g, level in shared or []
            ],
        }

    def grant(
        self, kind: str, target: int, user: int, level: int, expires: str | None = None
    ) -> None:
        self.members.setdefault((kind, target), {})[user] = {
            "access_level": level,
            "expires_at": expires,
        }

    # ── 规则

    def _ancestors(self, group_id: int) -> list[int]:
        out = []
        g = self.groups.get(group_id)
        while g and g["parent_id"]:
            out.append(g["parent_id"])
            g = self.groups.get(g["parent_id"])
        return out

    def _group_all(self, gid: int) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        for g in [gid, *self._ancestors(gid)]:
            for u, m in self.members.get(("groups", g), {}).items():
                if u not in out or m["access_level"] > out[u]["access_level"]:
                    out[u] = m
        return out

    def effective(self, kind: str, target: int) -> dict[int, dict[str, Any]]:
        out = dict(self.members.get((kind, target), {}))

        def take(u: int, m: dict[str, Any]) -> None:
            if u not in out or m["access_level"] > out[u]["access_level"]:
                out[u] = m

        if kind == "projects":
            p = self.projects[target]
            for u, m in self._group_all(p["namespace"]["id"]).items():
                take(u, m)
            shares = p["shared_with_groups"]
        else:
            for u, m in self._group_all(target).items():
                take(u, m)
            shares = self.groups[target]["shared_with_groups"]
        for s in shares:
            for u, m in self._group_all(s["group_id"]).items():
                take(u, {**m, "access_level": min(m["access_level"], s["group_access_level"])})
        return out

    # ── 应用

    def app(self) -> FastAPI:
        app = FastAPI()
        gl = self

        def auth(request: Request, *, admin: bool = True) -> dict[str, Any] | JSONResponse:
            gl.calls.append((request.method, request.url.path))
            tok = gl.tokens.get(request.headers.get("private-token") or "")
            if tok is None:
                return JSONResponse({"message": "401 Unauthorized"}, status_code=401)
            me = gl.users[tok["user"]]
            sudo = request.headers.get("sudo")
            if sudo:
                if "sudo" not in tok["scopes"] or not me["is_admin"]:
                    return JSONResponse({"error": "insufficient_scope"}, status_code=403)
                return gl.users[int(sudo)]
            if admin and not me["is_admin"]:
                return JSONResponse({"message": "403 Forbidden"}, status_code=403)
            return me

        def paged(request: Request, rows: list[Any]) -> list[Any]:
            page = int(request.query_params.get("page", 1))
            per = int(request.query_params.get("per_page", 20))
            return rows[(page - 1) * per : page * per]

        def member_out(u: int, m: dict[str, Any]) -> dict[str, Any]:
            user = gl.users[u]
            return {
                "id": u,
                "username": user["username"],
                "name": user["name"],
                "state": user["state"],
                "access_level": m["access_level"],
                "expires_at": m["expires_at"],
            }

        @app.get("/api/v4/version")
        async def version(request: Request) -> Any:
            me = auth(request, admin=False)
            if isinstance(me, JSONResponse):
                return me
            return {"version": gl.version, "revision": "abc"}

        @app.get("/api/v4/user")
        async def current(request: Request) -> Any:
            me = auth(request, admin=False)
            return me

        @app.get("/api/v4/personal_access_tokens/self")
        async def token_self(request: Request) -> Any:
            me = auth(request, admin=False)
            if isinstance(me, JSONResponse):
                return me
            tok = gl.tokens[request.headers["private-token"]]
            return {"name": "coderepo", "scopes": tok["scopes"], "expires_at": tok["expires_at"]}

        @app.get("/api/v4/users")
        async def users(request: Request, search: str | None = None) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            rows = [u for u in gl.users.values() if not u.get("bot")]
            if search:
                rows = [u for u in rows if search in u["username"] or search in (u["email"] or "")]
            return paged(request, sorted(rows, key=lambda u: u["id"]))

        @app.get("/api/v4/users/{uid}")
        async def user(uid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            if uid not in gl.users:
                return JSONResponse({"message": "404 User Not Found"}, status_code=404)
            return gl.users[uid]

        @app.post("/api/v4/users")
        async def create_user(request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            body = await request.json()
            assert body["force_random_password"] and body["skip_confirmation"]
            if any(u["username"] == body["username"] for u in gl.users.values()):
                return JSONResponse({"message": "Username has already been taken"}, status_code=409)
            if any(u["email"] == body["email"] for u in gl.users.values()):
                return JSONResponse({"message": "Email has already been taken"}, status_code=409)
            gl.next_id += 1
            row = gl.user(
                gl.next_id,
                body["username"],
                body["email"],
                name=body["name"],
                external=body.get("external", False),
            )
            return JSONResponse(row, status_code=201)

        @app.post("/api/v4/users/{uid}/block")
        async def block(uid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            gl.users[uid]["state"] = "blocked"
            return JSONResponse(True, status_code=201)

        @app.get("/api/v4/users/{uid}/keys")
        async def keys(uid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            return paged(request, [k for k in gl.keys.values() if k["user_id"] == uid])

        @app.post("/api/v4/users/{uid}/keys")
        async def add_key(uid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            body = await request.json()
            fp = fingerprint_of(body["key"])
            if any(fingerprint_of(k["key"]) == fp for k in gl.keys.values()):
                return JSONResponse(
                    {"message": {"fingerprint_sha256": ["has already been taken"]}}, status_code=400
                )
            gl.next_id += 1
            row = {
                "id": gl.next_id,
                "user_id": uid,
                "title": body["title"],
                "key": body["key"],
                "created_at": datetime.now(UTC).isoformat(),
            }
            gl.keys[gl.next_id] = row
            return JSONResponse(row, status_code=201)

        @app.delete("/api/v4/users/{uid}/keys/{kid}")
        async def delete_key(uid: int, kid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            k = gl.keys.get(kid)
            if k is None or k["user_id"] != uid:
                return JSONResponse({"message": "404 Key Not Found"}, status_code=404)
            del gl.keys[kid]
            return JSONResponse(None, status_code=204)

        @app.get("/api/v4/keys")
        async def key_by_fp(request: Request, fingerprint: str) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            for k in gl.keys.values():
                if fingerprint_of(k["key"]) == fingerprint:
                    return {**k, "user": gl.users[k["user_id"]]}
            return JSONResponse({"message": "404 Not found"}, status_code=404)

        def _visible(
            kind: str, rows: list[dict[str, Any]], me: dict[str, Any], request: Request
        ) -> list[dict[str, Any]]:
            min_level = request.query_params.get("min_access_level")
            if request.headers.get("sudo") or min_level:
                need = int(min_level or 10)
                rows = [
                    r
                    for r in rows
                    if gl.effective(kind, r["id"]).get(me["id"], {}).get("access_level", 0) >= need
                ]
            search = request.query_params.get("search")
            if search:
                key = "path_with_namespace" if kind == "projects" else "full_path"
                rows = [r for r in rows if search in r[key]]
            return rows

        @app.get("/api/v4/projects")
        async def projects(request: Request) -> Any:
            me = auth(request, admin=False)
            if isinstance(me, JSONResponse):
                return me
            rows = sorted(gl.projects.values(), key=lambda p: p["path_with_namespace"])
            return paged(request, _visible("projects", rows, me, request))

        @app.get("/api/v4/groups")
        async def groups(request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            rows = sorted(gl.groups.values(), key=lambda g: g["full_path"])
            return paged(request, _visible("groups", rows, me, request))

        def _target(kind: str, ident: str) -> int | None:
            if ident.isdigit():
                return int(ident)
            if kind == "groups":
                return next((g["id"] for g in gl.groups.values() if g["full_path"] == ident), None)
            return next(
                (p["id"] for p in gl.projects.values() if p["path_with_namespace"] == ident), None
            )

        @app.get("/api/v4/projects/{pid}")
        async def project(pid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            if pid not in gl.projects:
                return JSONResponse({"message": "404 Project Not Found"}, status_code=404)
            return gl.projects[pid]

        @app.get("/api/v4/groups/{ident:path}/members/all/{uid}")
        @app.get("/api/v4/projects/{ident:path}/members/all/{uid}")
        async def member_all(ident: str, uid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            kind = request.url.path.split("/")[3]
            target = _target(kind, ident)
            m = gl.effective(kind, target).get(uid) if target else None
            if m is None:
                return JSONResponse({"message": "404 Not found"}, status_code=404)
            return member_out(uid, m)

        @app.get("/api/v4/groups/{ident:path}/members/all")
        @app.get("/api/v4/projects/{ident:path}/members/all")
        async def members_all(ident: str, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            kind = request.url.path.split("/")[3]
            target = _target(kind, ident)
            if target is None:
                return JSONResponse({"message": "404 Not found"}, status_code=404)
            return paged(
                request, [member_out(u, m) for u, m in sorted(gl.effective(kind, target).items())]
            )

        @app.get("/api/v4/groups/{ident:path}/members/{uid}")
        @app.get("/api/v4/projects/{ident:path}/members/{uid}")
        async def member_direct(ident: str, uid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            kind = request.url.path.split("/")[3]
            m = gl.members.get((kind, _target(kind, ident) or -1), {}).get(uid)
            if m is None:
                return JSONResponse({"message": "404 Not found"}, status_code=404)
            return member_out(uid, m)

        @app.get("/api/v4/groups/{ident:path}/members")
        @app.get("/api/v4/projects/{ident:path}/members")
        async def members(ident: str, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            kind = request.url.path.split("/")[3]
            target = _target(kind, ident)
            if target is None:
                return JSONResponse({"message": "404 Not found"}, status_code=404)
            rows = gl.members.get((kind, target), {})
            return paged(request, [member_out(u, m) for u, m in sorted(rows.items())])

        @app.post("/api/v4/groups/{ident}/members")
        @app.post("/api/v4/projects/{ident}/members")
        async def add_member(ident: str, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            kind = request.url.path.split("/")[3]
            body = await request.json()
            rows = gl.members.setdefault((kind, int(ident)), {})
            if body["user_id"] in rows:
                return JSONResponse({"message": "Member already exists"}, status_code=409)
            rows[body["user_id"]] = {
                "access_level": body["access_level"],
                "expires_at": body.get("expires_at"),
            }
            return JSONResponse(member_out(body["user_id"], rows[body["user_id"]]), status_code=201)

        @app.put("/api/v4/groups/{ident}/members/{uid}")
        @app.put("/api/v4/projects/{ident}/members/{uid}")
        async def put_member(ident: str, uid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            kind = request.url.path.split("/")[3]
            rows = gl.members.get((kind, int(ident)), {})
            if uid not in rows:
                return JSONResponse({"message": "404 Not found"}, status_code=404)
            body = await request.json()
            rows[uid] = {"access_level": body["access_level"], "expires_at": body.get("expires_at")}
            return member_out(uid, rows[uid])

        @app.delete("/api/v4/groups/{ident}/members/{uid}")
        @app.delete("/api/v4/projects/{ident}/members/{uid}")
        async def delete_member(ident: str, uid: int, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            kind = request.url.path.split("/")[3]
            rows = gl.members.get((kind, int(ident)), {})
            if uid not in rows:
                return JSONResponse({"message": "404 Not found"}, status_code=404)
            del rows[uid]
            return JSONResponse(None, status_code=204)

        @app.get("/api/v4/groups/{ident:path}")
        async def group(ident: str, request: Request) -> Any:
            me = auth(request)
            if isinstance(me, JSONResponse):
                return me
            target = _target("groups", ident)
            if target is None:
                return JSONResponse({"message": "404 Group Not Found"}, status_code=404)
            return gl.groups[target]

        return app


def seed_company(gl: FakeGitLab) -> None:
    """原型里的例子：群组 platform、frontend；platform/atlas 共享给 frontend（报告者）。"""
    gl.user(1, "root", "root@company.com", is_admin=True)
    gl.token("glpat-admin-3f9a", 1)
    gl.user(101, "zhou.jx", "zhou.jx@company.com", name="周景行")
    gl.user(102, "ligong", "li.gong@company.com", name="李工")
    gl.user(103, "wangfang", "wang.fang@company.com", name="王芳")
    gl.user(104, "zhaoq", "zhao.q@company.com", name="赵强")
    gl.user(107, "sunlei", "sun.l@company.com", name="孙磊")
    gl.user(106, "liuyang", "liu.y@company.com", name="刘洋")
    gl.user(201, "old-contractor", "li.wei@vendor-x.com")
    gl.user(202, "ci-legacy", None)
    gl.group(10, "platform")
    gl.group(20, "frontend")
    gl.project(1027, "platform/atlas", 10, shared=[(20, 20)])
    gl.project(1028, "platform/infra-charts", 10)
    gl.grant("groups", 10, 101, 40)  # 周景行：platform 维护者
    gl.grant("groups", 10, 102, 50)  # 李工：platform 所有者
    gl.grant("groups", 10, 103, 20, "2026-12-31")  # 王芳：platform 报告者
    gl.grant("projects", 1027, 104, 30)  # 赵强：atlas 开发者（直接）
    gl.grant("projects", 1027, 201, 30)  # old-contractor：atlas 开发者（直接）
    gl.grant("groups", 20, 107, 30)  # 孙磊：frontend 开发者 → 共享到 atlas 封顶报告者
    gl.grant("projects", 1028, 104, 40)  # 赵强：infra-charts 维护者
