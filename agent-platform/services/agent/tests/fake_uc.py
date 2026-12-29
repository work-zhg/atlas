from __future__ import annotations

import json
import uuid
from collections import Counter
from typing import Any

import httpx
from atlas_agent.auth.catalog import ALL_OPERATIONS
from atlas_ucclient import GrantInfo, UserDept, UserDetail

TEST_USER = "00000000-0000-0000-0000-000000000001"
AS_USER = {"X-Uid": TEST_USER}
TEST_TENANT = "00000000-0000-0000-0000-00000000000a"

_ANYONE = {"can_access": True, "roles": [], "permissions": sorted(ALL_OPERATIONS), "menus": []}

_RANK = {"NONE": 0, "READ": 1, "WRITE": 2, "OWNER": 3}


def _person(
    uid: str, account: str, name: str, *, tenant: str = TEST_TENANT, dept: UserDept | None = None
) -> UserDetail:
    return {
        "id": uid,
        "tenant_id": tenant,
        "user_type": "human",
        "account": account,
        "name": name,
        "email": f"{account}@x.com",
        "status": "active",
        "dept": dept,
        "owner_id": None,
        "source_app": None,
        "external_ref": None,
        "manager": None,
        "locale": "zh-CN",
        "timezone": "Asia/Shanghai",
    }


class FakeUC:
    def __init__(self) -> None:
        self.users: dict[str, UserDetail] = {}
        self.snapshots: dict[str, dict[str, Any]] = {}
        self.data_levels: dict[str, dict[str, str]] = {}
        self.acl: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.digital: dict[str, dict[str, Any]] = {}
        self.seen: list[dict[str, str | None]] = []
        self.calls: Counter[str] = Counter()
        self.tenants: dict[str, str] = {}
        self.root_dept = str(uuid.uuid4())

    def add(
        self, account: str, ops: list[str], *, can_access: bool = True, tenant: str = TEST_TENANT
    ) -> str:
        uid = str(uuid.uuid4())
        self.tenants[uid] = tenant
        dept: UserDept = {"id": str(uuid.uuid4()), "path": "研发部"}
        self.users[account] = _person(uid, account, account.upper(), tenant=tenant, dept=dept)
        self.snapshots[uid] = {
            "can_access": can_access,
            "roles": ["ATLAS_MEMBER"],
            "permissions": ops,
            "menus": [{"name": "对话", "path": "/chat"}],
        }
        return uid

    def speak(self, uid: str, locale: str) -> None:
        self.users[uid] = {**_person(uid, "tester", "测试"), "locale": locale}

    def type_level(self, uid: str, code: str) -> str:
        if uid not in self.snapshots:
            return "OWNER"
        return self.data_levels.get(uid, {}).get(code, "NONE")

    def level(self, code: str, data_id: str, uid: str) -> str:
        own = [
            a["level"]
            for a in self.acl.get((code, data_id), [])
            if a["subject_type"] == "USER" and a["subject_id"] == uid
        ]
        return max([self.type_level(uid, code), *own], key=_RANK.__getitem__)

    def share(self, code: str, data_id: str, uid: str, level: str, subject: str = "USER") -> None:
        self.acl.setdefault((code, data_id), []).append(
            {"id": str(uuid.uuid4()), "level": level, "subject_type": subject, "subject_id": uid}
        )

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert "authorization" not in req.headers
        assert req.headers.get("x-caller-app") == "atlas"
        self.seen.append({k: req.headers.get(k) for k in ("x-uid", "x-auth-uid", "x-tenant-id")})
        path = req.url.path
        self.calls[path.removeprefix("/open/v1/")] += 1
        body = json.loads(req.content) if req.content else {}
        ok = httpx.Response
        code = body.get("data_code", "")
        if path == "/open/v1/data-permissions/type/batch":
            uid = body["user_id"]
            levels = {c: self.type_level(uid, c) for c in body["data_codes"]}
            return ok(200, json={"levels": levels})
        if path == "/open/v1/data-permissions/check/batch":
            uid = body["user_id"]
            return ok(200, json={"levels": {d: self.level(code, d, uid) for d in body["data_ids"]}})
        if path == "/open/v1/data-permissions/accessible/batch":
            users = {
                uid: {c: self._accessible(uid, c, body["min"]) for c in body["data_codes"]}
                for uid in body["user_ids"]
            }
            return ok(200, json={"users": users})
        if path == "/open/v1/data-permissions/batch":
            return self._write(code, [body], body.get("operator_id"))
        if path == "/open/v1/data-permissions/objects/batch":
            return self._write(code, body["objects"], body.get("operator_id"))
        if path == "/open/v1/data-permissions/acl/batch":
            return ok(200, json={"items": {d: self._acl(code, d) for d in body["data_ids"]}})
        if path.startswith("/open/v1/data-permissions/acl/"):
            acl_id = path.rsplit("/", 1)[1]
            for rows in self.acl.values():
                for a in list(rows):
                    if a["id"] == acl_id:
                        if req.method == "DELETE":
                            rows.remove(a)
                        else:
                            a["level"] = body.get("permission") or a["level"]
            return ok(200, json={"ok": True})
        if path == "/open/v1/data-objects":
            return ok(200, json={"ok": True})
        if path.startswith("/open/v1/digital-employees"):
            return self._digital(req.method, path, body)
        if path == "/open/v1/depts/tree":
            return ok(200, json=[{"id": self.root_dept, "parent_id": None, "name": "总部"}])
        uid = path.split("/")[4]
        tenant = self.tenants.get(uid, TEST_TENANT)
        claimed = req.headers.get("x-tenant-id")
        if claimed and claimed != tenant:
            return ok(404, json={"code": "USER_NOT_FOUND", "message": "用户不存在"})
        if path.endswith("/authz"):
            snap = self.snapshots.get(uid) or _ANYONE
            return ok(200, json={**snap, "user": {"id": uid, "tenant_id": tenant}})
        u = next((x for x in self.users.values() if x["id"] == uid), None)
        return ok(200, json=u or _person(uid, "tester", "测试"))

    def _accessible(self, uid: str, code: str, minimum: str) -> dict[str, Any]:
        items = {
            d: a["level"]
            for (c, d), rows in self.acl.items()
            if c == code
            for a in rows
            if (a["subject_type"], a["subject_id"]) == ("USER", uid)
            and _RANK[a["level"]] >= _RANK[minimum]
        }
        return {"items": items, "type_permission": self.type_level(uid, code)}

    def _acl(self, code: str, data_id: str) -> list[GrantInfo]:
        return [
            {
                "id": a["id"],
                "permission": a["level"],
                "subject": {"type": a["subject_type"], "id": a["subject_id"], "name": "某人"},
                "include_sub": a["subject_type"] == "DEPT",
                "source": "api",
                "granted_at": "2026-01-01T00:00:00+00:00",
            }
            for a in self.acl.get((code, data_id), [])
        ]

    def _write(self, code: str, objects: list[dict[str, Any]], op: str | None) -> httpx.Response:
        for o in objects:
            key = (code, o["data_id"])
            if key in self.acl:
                if op is None or self.level(*key, op) != "OWNER":
                    return httpx.Response(
                        403, json={"code": "OWNER_REQUIRED", "message": "需要 Owner"}
                    )
            elif not any(g["permission"] == "OWNER" for g in o["grants"]):
                return httpx.Response(
                    422, json={"code": "OWNER_REQUIRED", "message": "首写要 OWNER"}
                )
        for o in objects:
            for g in o["grants"]:
                self.share(code, o["data_id"], g["subject_id"], g["permission"], g["subject_type"])
        return httpx.Response(201, json={"added": sum(len(o["grants"]) for o in objects)})

    def _digital(self, method: str, path: str, body: dict[str, Any]) -> httpx.Response:
        parts = path.split("/")
        if len(parts) == 4:
            for de in self.digital.values():
                if de["external_ref"] == body["external_ref"]:
                    return httpx.Response(200, json=de)
            de_id = str(uuid.uuid4())
            de = {
                "id": de_id,
                "user_type": "digital",
                "account": f"dw-{de_id[:10]}",
                "name": body["name"][:32],
                "owner_id": body["owner_id"],
                "external_ref": body["external_ref"],
                "status": "active",
            }
            self.digital[de_id] = de
            self.snapshots[de_id] = {
                "can_access": True,
                "roles": [],
                "permissions": [],
                "menus": [],
            }
            person = _person(de_id, de["account"], de["name"])
            person.update(
                user_type="digital",
                email=None,
                owner_id=body["owner_id"],
                source_app="atlas",
                external_ref=body["external_ref"],
            )
            self.users[de["account"]] = person
            return httpx.Response(201, json=de)
        de = self.digital[parts[4]]
        if len(parts) == 6:
            de["status"] = "active" if parts[5] == "enable" else "disabled"
        elif method == "PATCH":
            de.update({k: v for k, v in body.items() if v is not None})
        return httpx.Response(200, json=de)
