from __future__ import annotations

from dataclasses import asdict
from typing import Annotated
from uuid import UUID

from atlas_appconfig import AppConfig, ConfigRoutes, ConfigScope
from atlas_tenancy import TenantScope
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ...auth.authz import require
from ...auth.dependency import current_principal
from ...auth.principal import Principal
from ...deps import SessionDep
from ...i18n import t
from ...services.tenant_settings import TenantSettings

__all__ = ["SETTINGS_MANAGE", "TenantSettingsRoutes", "tenant_config_router"]

SETTINGS_MANAGE = "settings:manage"

TenantSettingsRoutes = APIRouter(prefix="/tenant-settings", tags=["tenant-settings"])


class OwnQuotaOut(BaseModel):
    """null = 不限。"""

    running_runs: int | None
    sandboxes: int | None
    storage_bytes: int | None
    is_default: bool


class UsageOut(BaseModel):
    running_runs: int
    sandboxes: int
    storage_bytes: int


class PerPersonOut(BaseModel):
    """0 = 不限。"""

    running_runs: int
    sandboxes: int
    storage_bytes: int


class TenantSettingsOut(BaseModel):
    default_agent: UUID | None
    per_person: PerPersonOut
    quota: OwnQuotaOut
    usage: UsageOut
    can_manage: bool


@TenantSettingsRoutes.get("", response_model=TenantSettingsOut)
async def view(
    request: Request,
    session: SessionDep,
    principal: Annotated[Principal, Depends(current_principal)],
) -> TenantSettingsOut:
    settings: TenantSettings = request.app.state.tenant_settings
    seen = await settings.view(session)
    usage = seen.usage
    return TenantSettingsOut(
        default_agent=seen.default_agent,
        per_person=PerPersonOut(**asdict(seen.per_person)),
        quota=OwnQuotaOut(
            running_runs=usage.quota.running_runs,
            sandboxes=usage.quota.sandboxes,
            storage_bytes=usage.quota.storage_bytes,
            is_default=usage.is_default,
        ),
        usage=UsageOut(
            running_runs=usage.used.running_runs,
            sandboxes=usage.used.sandboxes,
            storage_bytes=usage.used.storage_bytes,
        ),
        can_manage=principal.has(SETTINGS_MANAGE),
    )


class GeneralAgentIn(BaseModel):
    model: str = Field(min_length=1, max_length=200)


class GeneralAgentOut(BaseModel):
    agent_id: UUID
    name: str
    created: bool
    shared_to_all: bool
    made_default: bool
    model_ready: bool


@TenantSettingsRoutes.post("/general-agent", response_model=GeneralAgentOut)
async def seed_general_agent(
    body: GeneralAgentIn,
    request: Request,
    principal: Annotated[Principal, Depends(require(SETTINGS_MANAGE))],
) -> GeneralAgentOut:
    """建好、启用、共享给全公司「可使用」；企业还没有首页默认就设为默认。归点按钮的管理员。"""
    r = await request.app.state.general_agent_seeder.seed(principal.uid, body.model)
    return GeneralAgentOut(
        agent_id=r.agent_id,
        name=r.name,
        created=r.created,
        shared_to_all=r.shared_to_all,
        made_default=r.made_default,
        model_ready=r.model_ready,
    )


async def _settings_user(
    request: Request, principal: Annotated[Principal, Depends(current_principal)]
) -> None:
    request.state.settings_user = principal


class SettingsGuard:
    async def view(self, request: Request) -> str:
        return str(request.state.settings_user.uid)

    async def edit(self, request: Request) -> str:
        principal: Principal = request.state.settings_user
        if not principal.has(SETTINGS_MANAGE):
            raise HTTPException(403, t("auth.notAllowed"))
        return str(principal.uid)

    async def tenant(self, request: Request) -> UUID:
        return TenantScope.require()


def tenant_config_router(config: AppConfig) -> APIRouter:
    routes = ConfigRoutes(
        config, SettingsGuard(), scope=ConfigScope.TENANT, prefix="/tenant-settings/configs"
    )
    out = APIRouter(prefix="/v1")
    out.include_router(routes.router, dependencies=[Depends(_settings_user)])
    return out
