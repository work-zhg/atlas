from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from atlas_base.i18n import t
from fastapi import Depends, HTTPException

from .context import TenantScope

__all__ = ["parse_tenant", "tenant_dependency"]


def parse_tenant(raw: Any) -> UUID | None:
    if isinstance(raw, UUID):
        return raw
    if not raw:
        return None
    try:
        return UUID(str(raw).strip())
    except ValueError:
        return None


def tenant_dependency(get_tenant: Callable[..., Any]) -> Callable[..., Any]:
    async def _enter(tenant: Any = Depends(get_tenant)) -> UUID:
        value = parse_tenant(tenant)
        if value is None:
            raise HTTPException(status_code=401, detail=t("common.tenantMissing"))
        TenantScope.bind(value)
        return value

    return _enter


class TenantIsolation:
    def __init__(self, app: Any) -> None:
        self._app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        with TenantScope.isolated():
            await self._app(scope, receive, send)


def tenant_log_fields() -> dict[str, str]:
    tenant = TenantScope.current()
    return {"tenant": str(tenant)} if tenant else {}
