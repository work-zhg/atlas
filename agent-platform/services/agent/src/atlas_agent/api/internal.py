from __future__ import annotations

from typing import Any

from atlas_tenancy import TenantScope, parse_tenant
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..bots import BotEvent, receive
from ..deps import RedisDep, SessionDep, SettingsDep
from ..device.registry import DeviceService
from ..errors import Forbidden, InvalidPairingCode, Unauthorized
from ..i18n import t

router = APIRouter(prefix="/internal", tags=["internal"], include_in_schema=False)


class RedeemIn(BaseModel):
    code: str = Field(min_length=4, max_length=32)
    report: dict[str, Any] = Field(default_factory=dict)


class AuthenticateIn(BaseModel):
    token: str = Field(min_length=8, max_length=256)
    report: dict[str, Any] = Field(default_factory=dict)


@router.post("/devices/redeem")
async def redeem_pairing_code(
    body: RedeemIn, session: SessionDep, redis: RedisDep, settings: SettingsDep
) -> JSONResponse:
    """码有效就建设备、发令牌：{device_uuid, owner_uuid, name, token}。令牌原文只返回这一次。"""
    service = DeviceService(session, redis=redis, pairing_ttl_s=settings.device_pairing_ttl_s)
    issued = await service.redeem(body.code, body.report)
    if issued is None:
        raise InvalidPairingCode(t("device.badPairingCode"))
    return JSONResponse(issued.to_json())


@router.post("/devices/authenticate")
async def authenticate_device(
    body: AuthenticateIn, session: SessionDep, request: Request
) -> JSONResponse:
    """→ {device_uuid, owner_uuid, name}；令牌不对或设备已吊销回 401。

    ★ 不查租户状态（不知道它）：租户停用后设备照样连得上，但这个租户的人发不起新的 run
      （用户中心回答无权限）；租户删除时设备行一起删，令牌就吊销了。
    """
    identity = await DeviceService(session).authenticate(body.token, body.report)
    if identity is None:
        raise Unauthorized(t("device.badToken"))
    return JSONResponse(identity.to_json())


@router.post("/bots/events", status_code=204)
async def bot_event(body: BotEvent, session: SessionDep, request: Request) -> None:
    """存下就答：消息服务只等 5 秒，没答就会再送。处理在定时任务里（bots/jobs.py）。"""
    if request.headers.get("x-caller-app") != "message":
        raise Forbidden(t("internal.messageServiceOnly"))
    tenant = parse_tenant(request.headers.get("x-tenant-id"))
    if tenant is None:
        raise Unauthorized(t("internal.tenantHeader"))
    TenantScope.bind(tenant)
    await receive(session, body)
