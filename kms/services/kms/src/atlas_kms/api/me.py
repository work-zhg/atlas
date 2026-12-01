"""GET /v1/me：当前管理员（网关写的身份 + 用户中心里的授权）。

401 = 没登录；403 NOT_KMS_ADMIN = 没开通。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from .deps import AdminDep, KmsDep
from .views import me_view

router = APIRouter(prefix="/v1", tags=["me"])


@router.get("/me")
async def me(p: AdminDep, kms: KmsDep) -> dict[str, Any]:
    return {
        **me_view(p),
        "rotation_days": kms.settings.rotation_days,
        "destroy_days": [kms.settings.destroy_min_days, kms.settings.destroy_max_days],
        "max_plaintext": kms.settings.max_plaintext,
    }
