from __future__ import annotations

import itertools
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_mcpgateway.access.key_access import KeyAccess
from atlas_mcpgateway.access.usercenter import (
    DATA_SERVER,
    DATA_TOOL,
    AclEntry,
    NewObject,
    tools_by_service,
)
from atlas_mcpgateway.errors import (
    Conflict,
    Forbidden,
    Invalid,
    Unauthorized,
    Unavailable,
)
from atlas_ucclient import AuthzSnapshot, CreatedDigital, DigitalGrants, HeldData, UserInfo
from fake_upstreams import MCP_TOKEN, REST_KEY

ADMIN = "00000000-0000-7000-8000-00000000000a"
ALICE = "00000000-0000-7000-8000-0000000000a1"
BOB = "00000000-0000-7000-8000-0000000000b0"
CAROL = "00000000-0000-7000-8000-0000000000c0"
ROBOT = "00000000-0000-7000-8000-0000000000d0"


TEST_TENANT = "00000000-0000-0000-0000-00000000000a"
OTHER_TENANT = "00000000-0000-0000-0000-00000000000b"
USERS_ELSEWHERE: dict[str, str] = {}
OPS_KEY = "test-ops-key"


def as_user(uid: str) -> dict[str, str]:
    return {"X-Uid": uid}


def in_tenant(tenant: str, **headers: str) -> dict[str, str]:
    return {"X-Tenant-Id": tenant, **headers}


def ops_request(method: str, path: str, body: object = None) -> dict[str, Any]:
    import json
    from uuid import uuid4

    from atlas_opsapi import OperatorStamp, sign

    raw = b"" if body is None else json.dumps(body).encode()
    stamp = OperatorStamp(operator_name="值班", idempotency_key=uuid4())
    headers = sign(OPS_KEY.encode(), method, path, raw, stamp=stamp)
    if body is not None:
        headers["Content-Type"] = "application/json"
    return {"content": raw, "headers": headers}


ATLAS = {"X-Caller-App": "atlas"}
_BY_ADMIN = {"X-Uid": ADMIN}


@dataclass
class _Row:
    id: str
    level: str
    subject: str


class FakePermissions:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], list[_Row]] = {}
        self.type_owners: dict[str, set[str]] = {DATA_SERVER: {ADMIN}, DATA_TOOL: {ADMIN}}
        self.accounts: dict[str, dict[str, Any]] = {
            ADMIN: {
                "id": ADMIN,
                "name": "管理员",
                "account": "admin",
                "user_type": "human",
                "status": "active",
            },
            ALICE: {
                "id": ALICE,
                "name": "alice",
                "account": "alice",
                "user_type": "human",
                "status": "active",
            },
            BOB: {
                "id": BOB,
                "name": "bob",
                "account": "bob",
                "user_type": "human",
                "status": "active",
            },
            CAROL: {
                "id": CAROL,
                "name": "carol",
                "account": "carol",
                "user_type": "human",
                "status": "active",
            },
            ROBOT: {
                "id": ROBOT,
                "name": "小报",
                "account": "dw-000001",
                "user_type": "digital",
                "status": "active",
            },
        }
        self.stand_in_rows: dict[str, CreatedDigital] = {}
        self.elsewhere: dict[str, list[HeldData]] = {}
        self.git_open: set[str] = set()
        self.companies_off: set[str] = set()
        self.holder_checks = 0
        self.down = False
        self.calls = 0
        self._ids = itertools.count(1)

    def _check(self) -> None:
        self.calls += 1
        if self.down:
            raise Unavailable("用户中心暂不可用", code="AUTHZ_UNAVAILABLE")

    def _active(self, uid: str) -> bool:
        return self.accounts.get(uid, {}).get("status") == "active"

    def _owner(self, code: str, data_id: str, user: str) -> bool:
        if user in self.type_owners.get(code, set()):
            return True
        return any(
            r.subject == user and r.level == "OWNER" for r in self.objects.get((code, data_id), [])
        )

    def _ids_with(self, code: str, subject: str, level: str) -> frozenset[str]:
        rank = {"READ": 1, "OWNER": 3}
        return frozenset(
            data_id
            for (c, data_id), rows in self.objects.items()
            if c == code
            and any(r.subject == subject and rank[r.level] >= rank[level] for r in rows)
        )

    async def key_access(self, subjects: Collection[str]) -> dict[str, KeyAccess]:
        self._check()
        return {
            s: KeyAccess.of(
                tools_by_service(
                    self._ids_with(DATA_SERVER, s, "READ"), self._ids_with(DATA_TOOL, s, "READ")
                )
            )
            for s in subjects
            if self._active(s)
        }

    async def authz(self, uid: str, tenant: UUID) -> AuthzSnapshot:
        home = USERS_ELSEWHERE.get(uid)
        if home is not None and home != str(tenant):
            raise Unauthorized("请先登录")
        if self.down:
            raise Unavailable("用户中心暂不可用", code="AUTHZ_UNAVAILABLE")
        self.holder_checks += uid != ADMIN
        if not self._active(uid):
            raise Unauthorized("账号已停用")
        return AuthzSnapshot(
            uid,
            tenant=tenant,
            can_access=str(tenant) not in self.companies_off,
            operations=frozenset({"mcp:manage"} if uid == ADMIN else ()),
        )

    async def user_by_account(self, account: str) -> dict[str, Any] | None:
        return next((u for u in self.accounts.values() if u["account"] == account), None)

    async def owned(self, user: str) -> tuple[frozenset[str], bool]:
        self._check()
        return self._ids_with(DATA_SERVER, user, "OWNER"), user in self.type_owners[DATA_SERVER]

    async def register(self, data_code: str, objects: Sequence[NewObject]) -> None:
        self._check()
        for o in objects:
            if self.objects.get((data_code, o.data_id)):
                raise Conflict(f"已经登记过 {data_code} {o.data_id}", code="UC_REGISTERED")
            if not o.owners:
                raise Invalid("第一次授权中必须至少有一条 OWNER", code="OWNER_REQUIRED")
        for o in objects:
            self.objects[(data_code, o.data_id)] = [
                *(_Row(str(next(self._ids)), "OWNER", u) for u in o.owners),
                *(_Row(str(next(self._ids)), "READ", u) for u in o.readers),
            ]

    async def rename(self, data_code: str, data_id: str, name: str) -> None:
        self._check()

    async def drop(self, data_code: str, data_ids: Collection[str]) -> None:
        if not data_ids:
            return
        self._check()
        for data_id in data_ids:
            self.objects.pop((data_code, data_id), None)

    async def acl(self, data_code: str, data_ids: Collection[str]) -> dict[str, list[AclEntry]]:
        if not data_ids:
            return {}
        self._check()
        return {
            i: [
                AclEntry(
                    r.id,
                    r.level,
                    "USER",
                    r.subject,
                    self.accounts.get(r.subject, {}).get("name", ""),
                )
                for r in self.objects.get((data_code, i), [])
            ]
            for i in data_ids
        }

    async def grant(
        self,
        data_code: str,
        data_ids: Collection[str],
        operator: str,
        *,
        level: str,
        users: Sequence[str],
    ) -> None:
        if not data_ids or not users:
            return
        self._check()
        for data_id in data_ids:
            if not self.objects.get((data_code, data_id)):
                raise Invalid("第一次授权中必须至少有一条 OWNER", code="OWNER_REQUIRED")
            if not self._owner(data_code, data_id, operator):
                raise Forbidden("只有 Owner 可以修改授权", code="NOT_DATA_OWNER")
        for data_id in data_ids:
            rows = self.objects[(data_code, data_id)]
            for u in users:
                existing = next((r for r in rows if r.subject == u), None)
                if existing is not None:
                    existing.level = level
                else:
                    rows.append(_Row(str(next(self._ids)), level, u))

    async def revoke(self, acl_ids: Collection[str], operator: str) -> None:
        if not acl_ids:
            return
        self._check()
        left = {}
        for (code, data_id), rows in self.objects.items():
            hit = [r for r in rows if r.id in acl_ids]
            if not hit:
                continue
            if not self._owner(code, data_id, operator):
                raise Forbidden("只有 Owner 可以修改授权", code="NOT_DATA_OWNER")
            left[(code, data_id)] = [r for r in rows if r not in hit]
            if not any(r.level == "OWNER" for r in left[(code, data_id)]):
                raise Conflict("不能删掉最后一个 Owner", code="LAST_DATA_OWNER")
        self.objects |= left

    async def user(self, uid: str) -> dict[str, Any] | None:
        self._check()
        return self.accounts.get(uid)

    async def search_users(self, q: str) -> list[dict[str, Any]]:
        self._check()
        return [u for u in self.accounts.values() if u["user_type"] == "human" and q in u["name"]]

    async def users(self, uids: Collection[str]) -> dict[str, UserInfo]:
        self._check()
        return {u: self.accounts[u] for u in uids if u in self.accounts}  # type: ignore[misc]

    def add_stand_in(self, name: str, tenant: str = TEST_TENANT) -> str:
        uid = f"00000000-0000-7000-9000-{len(self.stand_in_rows) + 1:012d}"
        self.stand_in_rows[uid] = {
            "id": uid,
            "tenant_id": tenant,
            "external_ref": f"key:{name}",
            "name": f"MCP · {name}",
            "status": "active",
        }
        self.accounts[uid] = {
            "id": uid,
            "name": f"MCP · {name}",
            "account": f"dw-{uid[-6:]}",
            "user_type": "digital",
            "status": "active",
        }
        return uid

    def give(self, code: str, data_id: str, subject: str) -> None:
        rows = self.objects.setdefault(
            (code, data_id), [_Row(str(next(self._ids)), "OWNER", ADMIN)]
        )
        rows.append(_Row(str(next(self._ids)), "READ", subject))

    async def stand_ins(self) -> list[CreatedDigital]:
        self._check()
        return list(self.stand_in_rows.values())

    async def stand_in_grants(self, uids: Collection[str]) -> dict[str, DigitalGrants]:
        self._check()
        return {
            uid: {
                "data": [
                    *(
                        HeldData(
                            app="mcp-gateway",
                            data_code=code,
                            data_id=data_id,
                            data_name=None,
                            permission="READ",
                        )
                        for (code, data_id), rows in self.objects.items()
                        if any(r.subject == uid for r in rows)
                    ),
                    *self.elsewhere.get(uid, []),
                ],
                "roles": [],
            }
            for uid in uids
            if uid in self.stand_in_rows
        }

    async def retire_stand_in(self, uid: str) -> bool:
        self._check()
        if uid in self.git_open:
            self.stand_in_rows[uid]["status"] = "disabled"
            return False
        del self.stand_in_rows[uid], self.accounts[uid]
        for data, rows in self.objects.items():
            self.objects[data] = [r for r in rows if r.subject != uid]
        return True

    def readers(self, code: str, data_id: str) -> set[str]:
        return {r.subject for r in self.objects.get((code, data_id), []) if r.level == "READ"}

    def owners_of(self, code: str, data_id: str) -> set[str]:
        return {r.subject for r in self.objects.get((code, data_id), []) if r.level == "OWNER"}


async def apply_user_key(client: Any, uid: str) -> dict[str, Any]:
    r = await client.post("/api/v1/keys/me", headers=as_user(uid))
    assert r.status_code == 201, r.text
    return dict(r.json())


async def agent_key(
    client: Any, code: str, *, holder: str = ROBOT, name: str = ""
) -> dict[str, Any]:
    r = await client.post(
        "/internal/client-keys",
        json={
            "client_type": "Agent",
            "client_code": code,
            "name": name or code,
            "holder_uid": holder,
        },
        headers=ATLAS,
    )
    assert r.status_code == 200, r.text
    return dict(r.json())


CRM = ("get_customer", "search_customers", "create_ticket")


def rest_at(base: str, **over: Any) -> dict[str, Any]:
    return {
        "kind": "rest",
        "address": f"{base}/rest/openapi.json",
        "base_url": f"{base}/rest/api",
        "credential": {"type": "apikey", "where": "header", "key": "X-Api-Key", "secret": REST_KEY},
        **over,
    }


def mcp_at(base: str, name: str = "jira", **over: Any) -> dict[str, Any]:
    credential = {"type": "bearer", "secret": MCP_TOKEN}
    return {"kind": "mcp", "address": f"{base}/mcp/{name}", "credential": credential, **over}


async def start_draft(
    client: Any, where: dict[str, Any], *, tenant: str = TEST_TENANT
) -> dict[str, Any]:
    r = await client.post("/api/v1/services", json=where, headers=in_tenant(tenant, **_BY_ADMIN))
    assert r.status_code == 201, r.text
    return dict(r.json())


async def add_service(
    client: Any,
    where: dict[str, Any],
    *,
    name: str,
    keep: Collection[str] | None = None,
    everyone: bool = False,
    tools: Sequence[dict[str, Any]] = (),
    tenant: str = TEST_TENANT,
    **changes: Any,
) -> dict[str, Any]:
    headers = in_tenant(tenant, **_BY_ADMIN)

    async def ask(method: str, path: str, body: Any = None) -> dict[str, Any]:
        r = await client.request(method, f"/api/v1/services/{path}", json=body, headers=headers)
        assert r.status_code in (200, 201), r.text
        return dict(r.json())

    draft = await start_draft(client, where, tenant=tenant)
    await ask("PATCH", draft["name"], {"name": name, **changes})
    for tool in tools:
        await ask("POST", f"{name}/tools", tool)
    found = [t["name"] for t in draft["tools"]]
    wanted = found if keep is None else list(keep)
    for active, chosen in ((True, wanted), (False, [n for n in found if n not in wanted])):
        if chosen:
            await ask("POST", f"{name}/tools/status", {"tools": chosen, "active": active})
    await ask("PUT", f"{name}/scope", {"everyone": True})
    out = await ask("POST", f"{name}/enable")
    if not everyone:
        await ask("PUT", f"{name}/scope", {"everyone": False})
        out = await ask("GET", name)
    return out


def _kind(member: str) -> str:
    return "person" if member.count("-") == 4 else "agent"


async def grant(
    client: Any,
    service: str,
    member: str,
    tools: Sequence[str] | None = None,
    *,
    by: str = ADMIN,
    kind: str | None = None,
) -> Any:
    given = {"kind": kind or _kind(member), "id": member, "tools": tools}
    return await client.put(
        f"/api/v1/services/{service}/scope/members",
        json={"members": [given]},
        headers=as_user(by),
    )


async def revoke(
    client: Any, service: str, member: str, *, by: str = ADMIN, kind: str | None = None
) -> Any:
    path = f"/api/v1/services/{service}/scope/members/{kind or _kind(member)}/{member}"
    return await client.delete(path, headers=as_user(by))


async def members_of(client: Any, service: str, *, by: str = ADMIN) -> dict[str, list[str] | None]:
    r = await client.get(f"/api/v1/services/{service}/scope", headers=as_user(by))
    assert r.status_code == 200, r.text
    return {m["id"]: m["tools"] for m in r.json()["members"]}


def mcp_client(app: Any, service: str, key: str | None, **headers: str) -> Any:
    import httpx2
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    def factory(headers: Any = None, timeout: Any = None, auth: Any = None, **_: Any) -> Any:
        return httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), headers=headers, timeout=timeout, auth=auth
        )

    sent = dict(headers)
    if key is not None:
        sent["Authorization"] = f"Bearer {key}"
    transport = StreamableHttpTransport(
        f"http://gateway/mcp/{service}", headers=sent, httpx_client_factory=factory
    )
    return Client(transport, mode="legacy")
