from __future__ import annotations

from fastapi import APIRouter

from .deps import AdminDep, KmsDep
from .views import AdminOut, me_view

router = APIRouter(prefix="/v1", tags=["me"])


class MeOut(AdminOut):
    rotation_days: int
    destroy_days: tuple[int, int]
    max_plaintext: int


@router.get("/me")
async def me(p: AdminDep, kms: KmsDep) -> MeOut:
    return {
        **me_view(p),
        "rotation_days": kms.settings.rotation_days,
        "destroy_days": (kms.settings.destroy_min_days, kms.settings.destroy_max_days),
        "max_plaintext": kms.settings.max_plaintext,
    }
