from __future__ import annotations

from typing import TypedDict

from fastapi import APIRouter, Request

from ..access import Level
from ..audit import AuditAction, AuditLog
from .deps import AdminDep, KmsDep, SessionDep, admin_meta

router = APIRouter(prefix="/v1/root", tags=["root"])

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
        "can_rewrap": p.level() >= Level.OWNER,
    }


class RewrapRootOut(TypedDict):
    rewrapped: int
    current: str
    remaining: int


@router.post("/rewrap")
async def rewrap_root(
    request: Request, p: AdminDep, kms: KmsDep, session: SessionDep
) -> RewrapRootOut:
    p.require(Level.OWNER, what="更换根密钥")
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
