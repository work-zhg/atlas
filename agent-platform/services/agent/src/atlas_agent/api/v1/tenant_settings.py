"""租户设置（c4-model/agent/code-tenant-settings.html · TenantSettingsRoutes）。

    GET   /v1/tenant-settings                       本租户的默认智能体、每人上限，只读的份额和用量
    POST  /v1/tenant-settings/general-agent         一键创建通用助手（和开通初始化同一份配置、
                                                    同一个建法：ops/setup.py · GeneralAgentSeeder）
    *     /v1/tenant-settings/configs[/{key}…]      应用配置库的租户设置（scope=TENANT）：列出、
                                                    改值、历史、回滚。看要登录，改要 settings:manage

租户管理员管自己租户的地方。默认智能体、每人上限存在应用配置库的租户设置里，没改过的用系统值
（运营中心经运营接口定）。租户指令在 /v1/instructions/tenant，系统功能用哪个模型在
/v1/service-models，默认智能体也可以经 /v1/agents/default 改（会校验智能体）。

★ 租户取当前请求的租户（解析主体时已进入），不从请求参数里取。
★ 每人上限高于本租户份额时不报错：准入先判租户份额，多出来的那部分用不上（容量组件）。
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from atlas_appconfig import AppConfig, ConfigRoutes, ConfigScope
from atlas_tenancy import TenantScope
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ...auth.authz import require
from ...auth.dependency import current_principal
from ...auth.principal import Principal
from ...capacity import CapacityService
from ...deps import SessionDep

__all__ = ["SETTINGS_MANAGE", "router", "tenant_config_router"]

#: 租户管理员的操作码：改本租户的设置（租户管理员角色带它）
SETTINGS_MANAGE = "settings:manage"

router = APIRouter(prefix="/tenant-settings", tags=["tenant-settings"])


class QuotaOut(BaseModel):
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
    quota: QuotaOut
    usage: UsageOut
    can_manage: bool


@router.get("", response_model=TenantSettingsOut)
async def view(
    request: Request,
    session: SessionDep,
    principal: Annotated[Principal, Depends(current_principal)],
) -> TenantSettingsOut:
    config = request.app.state.runtime_config
    capacity: CapacityService = request.app.state.capacity
    raw = await config.default_agent()
    try:
        default_agent: UUID | None = UUID(raw)
    except ValueError:
        default_agent = None
    runs, sandboxes, storage = await config.per_person()
    usage = await capacity.usage(session)
    return TenantSettingsOut(
        default_agent=default_agent,
        per_person=PerPersonOut(running_runs=runs, sandboxes=sandboxes, storage_bytes=storage),
        quota=QuotaOut(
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
    #: 管理员在弹窗里选的模型（标识 general 的智能体已经有了就不用它）
    model: str = Field(min_length=1, max_length=200)


class GeneralAgentOut(BaseModel):
    agent_id: UUID
    name: str
    created: bool
    shared_to_all: bool
    made_default: bool
    #: 智能体的模型 Key 里已有这个模型；否则要模型管理员分配
    model_ready: bool


@router.post("/general-agent", response_model=GeneralAgentOut)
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
    """应用配置库租户设置接口的守卫：看要登录，改要 settings:manage；租户取当前请求的租户。"""

    async def view(self, request: Request) -> str:
        return str(request.state.settings_user.uid)

    async def edit(self, request: Request) -> str:
        principal: Principal = request.state.settings_user
        if not principal.has(SETTINGS_MANAGE):
            raise HTTPException(403, "没有权限执行该操作")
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
