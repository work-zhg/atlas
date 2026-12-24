"""管理接口 · 根密钥。

    GET  /v1/root           来源、文件里有哪几把、哪把是当前的、各包着几份材料（任何管理员都能看）
    POST /v1/root/rewrap    把不是当前根密钥包的材料都改用当前的重新包（「全部密钥」Owner）

换根四步（c4-model/kms/design-kms.html 原理 7）只有第 3 步在这里做；加新根密钥、滚动重启、去掉旧的
是运维在 Secret 和部署上做。
"""

from __future__ import annotations

from typing import TypedDict

from fastapi import APIRouter, Request

from ..access import AdminLevel
from ..audit import AuditAction, AuditLog
from .deps import AdminDep, KmsDep, SessionDep, admin_meta

router = APIRouter(prefix="/v1/root", tags=["root"])

#: 一次请求最多重新包这么多批（一批 50 份）；正常只有几十份，一批就完
_MAX_BATCHES = 40


class RootStatusRoot(TypedDict):
    id: str
    current: bool
    materials: int
    missing: bool


class RootStatusOut(TypedDict):
    source: str
    path: str
    instance: str
    current: str
    materials: int
    roots: list[RootStatusRoot]
    can_rewrap: bool


@router.get("")
async def root_status(p: AdminDep, kms: KmsDep, session: SessionDep) -> RootStatusOut:
    usage = await kms.vault(session).root_status()
    return {
        "source": kms.settings.root_keys_source,
        "path": kms.settings.root_keys_file,
        "instance": kms.settings.instance,
        "current": kms.keyring.current().root_id,
        "materials": sum(u.materials for u in usage),
        "roots": [
            {"id": u.root_id, "current": u.current, "materials": u.materials, "missing": u.missing}
            for u in usage
        ],
        "can_rewrap": p.level() >= AdminLevel.OWNER,
    }


class RewrapRootOut(TypedDict):
    rewrapped: int
    current: str
    remaining: int


@router.post("/rewrap")
async def rewrap_root(
    request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> RewrapRootOut:
    p.require(AdminLevel.OWNER, what="换根")
    vault = kms.vault(session)
    total = 0
    for _ in range(_MAX_BATCHES):
        n = await vault.rewrap_root()
        total += n
        if n == 0:
            break
    current = kms.keyring.current().root_id
    AuditLog(session).record(
        admin_meta(request, kms, p),
        AuditAction.ROOT_REWRAP,
        params={"to": current, "count": total},
    )
    usage = await vault.root_status()
    remaining = sum(u.materials for u in usage if not u.current)
    return {"rewrapped": total, "current": current, "remaining": remaining}
