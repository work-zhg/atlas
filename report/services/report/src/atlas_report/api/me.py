"""GET /v1/me：我是谁、能不能管（前端按它显隐「分析库」「新建数据集」这些入口）。"""

from __future__ import annotations

from typing import TypedDict

from fastapi import APIRouter

from .deps import CallerDep

router = APIRouter(prefix="/v1", tags=["我"])


class MeOut(TypedDict):
    uid: str
    name: str
    account: str
    tenant_uuid: str
    manager: bool


@router.get("/me")
async def me(c: CallerDep) -> MeOut:
    return {
        "uid": c.operator_uid,
        "name": c.name,
        "account": c.snapshot.account,
        "tenant_uuid": str(c.tenant_uuid),
        "manager": c.manager,
    }
