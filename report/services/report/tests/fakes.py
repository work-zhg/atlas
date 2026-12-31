from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

from atlas_dataviews import DATA_TYPE as VIEW_CODE
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from view_lake import CLOUD, NAMES, NORTH, PLATFORM

TENANT, OTHER_TENANT = NORTH, CLOUD
DATA_CODE = "ReportDataset"
MANAGE, MANAGE_PLATFORM = "report:manage", "platform_report:manage"


@dataclass
class Person:
    uid: str
    name: str
    account: str
    tenant: UUID = TENANT
    status: str = "active"
    can_access: bool = True
    manager: bool = False
    platform: bool = False
    all_datasets: bool = False
    datasets: dict[str, str] = field(default_factory=dict)
    views: dict[str, str] = field(default_factory=dict)


@dataclass
class FakeUserCenter:
    people: dict[str, Person] = field(default_factory=dict)
    objects: dict[str, tuple[str, str, UUID]] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)
    view_owner: str = "林溪"
    has_platform: bool = True
    down: bool = False

    def add(self, name: str, account: str, **kw: Any) -> Person:
        uid = kw.pop("uid", None) or str(uuid4())
        p = Person(uid, name, account, **kw)
        self.people[uid] = p
        return p

    def grant(self, person: Person, dataset_uuid: str, level: str = "READ") -> None:
        person.datasets[str(dataset_uuid)] = level

    def held(self, person: Person) -> dict[str, str]:
        granted = {d: level for d, level in person.datasets.items() if d in self.objects}
        owned = {
            d: "OWNER"
            for d, (_, owner, t) in self.objects.items()
            if owner == person.uid and t == person.tenant
        }
        return granted | owned

    def owners(self, data_id: str) -> list[str]:
        _, owner, tenant = self.objects[data_id]
        also = [
            p.name
            for p in self.people.values()
            if p.tenant == tenant and p.datasets.get(data_id) == "OWNER"
        ]
        return [self.people[owner].name, *also]

    def app(self) -> FastAPI:
        api = FastAPI()
        uc = self

        @api.middleware("http")
        async def _record(request: Request, call_next: Any) -> Any:
            uc.calls.append((request.method, request.url.path))
            if uc.down:
                return JSONResponse({"message": "down"}, status_code=503)
            return await call_next(request)

        def tenant_of(request: Request) -> UUID:
            return UUID(request.headers["x-tenant-id"])

        @api.get("/open/v1/tenants")
        async def tenants() -> Any:
            return [
                {"id": str(u), "name": n, "is_system": u == PLATFORM}
                for u, n in NAMES.items()
                if u != PLATFORM or uc.has_platform
            ]

        @api.get("/open/v1/users/{uid}/authz")
        async def authz(uid: str) -> Any:
            p = uc.people.get(uid)
            if p is None:
                return JSONResponse({"message": "no user"}, status_code=404)
            held = [MANAGE] * p.manager + [MANAGE_PLATFORM] * p.platform
            return {
                "user": {
                    "id": p.uid,
                    "account": p.account,
                    "name": p.name,
                    "status": p.status,
                    "tenant_id": str(p.tenant),
                },
                "can_access": p.can_access,
                "roles": [],
                "permissions": held,
            }

        @api.post("/open/v1/users/batch")
        async def users(request: Request) -> Any:
            ids = [str(UUID(i)) for i in (await request.json())["ids"]]
            people = [uc.people[i] for i in ids if i in uc.people]
            return [
                {"id": p.uid, "name": p.name, "account": p.account}
                for p in people
                if p.tenant == tenant_of(request)
            ]

        @api.post("/open/v1/data-permissions/accessible/batch")
        async def accessible(request: Request) -> Any:
            body = await request.json()
            assert body["data_codes"] == [DATA_CODE]
            people = [uc.people[i] for i in body["user_ids"] if i in uc.people]
            return {
                "users": {
                    p.uid: {
                        DATA_CODE: {
                            "items": uc.held(p),
                            "type_permission": "READ" if p.all_datasets else "NONE",
                        }
                    }
                    for p in people
                }
            }

        @api.post("/open/v1/data-permissions/check/batch")
        async def check(request: Request) -> Any:
            body = await request.json()
            assert body["data_code"] == VIEW_CODE
            p = uc.people[body["user_id"]]
            assert p.tenant == tenant_of(request)
            return {"levels": {i: p.views.get(i, "NONE") for i in body["data_ids"]}}

        @api.post("/open/v1/data-permissions/acl/batch")
        async def acl(request: Request) -> Any:
            body, tenant = await request.json(), tenant_of(request)

            def owned(data_id: str) -> list[str]:
                if body["data_code"] == VIEW_CODE:
                    return [uc.view_owner] if uc.view_owner else []
                known = data_id in uc.objects and uc.objects[data_id][2] == tenant
                return uc.owners(data_id) if known else []

            return {
                "items": {
                    i: [{"permission": "OWNER", "subject": {"name": n}} for n in owned(i)]
                    for i in body["data_ids"]
                }
            }

        @api.post("/open/v1/data-permissions/objects/batch", status_code=201)
        async def batch(request: Request) -> Any:
            body = await request.json()
            assert body["data_code"] == DATA_CODE
            [obj] = body["objects"]
            owner = next(g["subject_id"] for g in obj["grants"] if g["permission"] == "OWNER")
            uc.objects[obj["data_id"]] = (obj["data_name"], owner, tenant_of(request))
            return {"ok": True}

        @api.patch("/open/v1/data-objects")
        async def rename(request: Request) -> Any:
            body = await request.json()
            _, owner, t = uc.objects[body["data_id"]]
            uc.objects[body["data_id"]] = (body["data_name"], owner, t)
            return {"ok": True}

        @api.post("/open/v1/data-permissions/objects/delete")
        async def drop(request: Request) -> Any:
            for data_id in (await request.json())["data_ids"]:
                uc.objects.pop(data_id, None)
                for p in uc.people.values():
                    p.datasets.pop(data_id, None)
            return {"deleted_acls": 1}

        return api
