"""测试替身：用户中心（进程内 ASGI）。

只实现本服务用到的开放接口，行为按用户中心的规则来：授权快照里带所属企业和操作码；
私有数据集登记成「报表数据集」的数据对象，第一条授权是 Owner；
accessible 按人列出能看的数据对象（含编码级「全部」）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

TENANT = UUID("00000000-0000-0000-0000-0000000e0001")
OTHER_TENANT = UUID("00000000-0000-0000-0000-0000000e0002")
DATA_CODE = "ReportDataset"
MANAGE = "report:manage"


@dataclass
class Person:
    uid: str
    name: str
    account: str
    tenant: UUID = TENANT
    status: str = "active"
    can_access: bool = True
    manager: bool = False
    #: 「全部报表数据集」编码级授权
    all_datasets: bool = False
    #: 逐个授的私有数据集
    datasets: set[str] = field(default_factory=set)


@dataclass
class FakeUserCenter:
    people: dict[str, Person] = field(default_factory=dict)
    #: 登记过的数据对象：data_id → (名称, Owner uid, 企业)
    objects: dict[str, tuple[str, str, UUID]] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)
    down: bool = False

    def add(self, name: str, account: str, **kw: Any) -> Person:
        uid = kw.pop("uid", None) or str(uuid4())
        p = Person(uid, name, account, **kw)
        self.people[uid] = p
        return p

    def grant(self, person: Person, dataset_uuid: str) -> None:
        person.datasets.add(str(dataset_uuid))

    def readable(self, person: Person) -> set[str]:
        owned = {
            d
            for d, (_, owner, t) in self.objects.items()
            if owner == person.uid and t == person.tenant
        }
        granted = {d for d in person.datasets if d in self.objects}
        return owned | granted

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

        @api.get("/open/v1/users/{uid}/authz")
        async def authz(uid: str) -> Any:
            p = uc.people.get(uid)
            if p is None:
                return JSONResponse({"message": "no user"}, status_code=404)
            return {
                "user": {
                    "id": p.uid,
                    "account": p.account,
                    "name": p.name,
                    "status": p.status,
                    "tenant_id": str(p.tenant),
                },
                "can_access": p.can_access,
                "roles": ["report_admin"] if p.manager else [],
                "permissions": [MANAGE] if p.manager else [],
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
                            "items": dict.fromkeys(sorted(uc.readable(p)), "READ"),
                            "type_permission": "READ" if p.all_datasets else "NONE",
                        }
                    }
                    for p in people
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
                    p.datasets.discard(data_id)
            return {"deleted_acls": 1}

        @api.get("/open/v1/data-permissions/holders")
        async def holders(data_code: str, data_id: str) -> Any:
            obj = uc.objects.get(data_id)
            if obj is None:
                return JSONResponse({"message": "no object"}, status_code=404)
            owner = uc.people[obj[1]]
            return [
                {
                    "user": {"id": owner.uid, "account": owner.account, "name": owner.name},
                    "permission": "OWNER",
                    "sources": [],
                }
            ]

        return api
