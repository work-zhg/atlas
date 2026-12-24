"""自助注册（c4-model/opscenter/code-signup.html）。

注册页（统一登录里），不用登录 —— API 网关把 /opscenter/api/v1/signup、/opscenter/api/v1/signup/…
登记成匿名接口（不验 JWT，照样清身份头）：

    GET  /api/v1/signup/status          是否开放、服务条款链接
    GET  /api/v1/signup/codes/{code}    企业代码能不能用（同一 IP 每分钟限频）
    POST /api/v1/signup                 提交注册（同一 IP 每小时限频、全平台每天封顶）
    POST /api/v1/signup/result          凭回执查结果（回执放请求体，不进访问日志）

运营人员（租户模块，经网关验 JWT）：

    GET  /api/signup/settings           注册设置（只读）
    PUT  /api/signup/settings           改注册设置（读写，按版本号）
    GET  /api/signup/records            注册记录（只读）

★ 这一组只能做一件事：按注册方案开通企业。请求体只认企业名、企业代码、姓名、账号、密码和同意条款，
  带了别的（应用、份额……）一概不认。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from ..gateway import OpsClient
from ..settings import OpsSettings
from ..signup import (
    CodeCheckOut,
    SignedUpOut,
    SignupForm,
    SignupRecordOut,
    SignupResultOut,
    SignupService,
    SignupSettingsOut,
    SignupStatusOut,
)
from .deps import ClientDep, SessionDep, SettingsDep, TenantReadDep, TenantWriteDep

public = APIRouter(prefix="/api/v1/signup", tags=["signup"])
router = APIRouter(prefix="/api/signup", tags=["signup"])


def _client_ip(request: Request) -> str:
    """网关是第一跳，X-Forwarded-For 只有它写的真实客户端 IP（内部 Ingress 原样信任）。"""
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:45] or "unknown"
    return request.client.host if request.client else "unknown"


def _service(session: AsyncSession, client: OpsClient, settings: OpsSettings) -> SignupService:
    return SignupService(session, client, tz=ZoneInfo(settings.signup_timezone))


class SignupIn(BaseModel):
    company_name: str = Field(max_length=200)
    code: str = Field(max_length=64)
    admin_name: str = Field(max_length=200)
    account: str = Field(max_length=64)
    password: SecretStr = Field(max_length=128)
    accept_terms: bool = False


class ResultIn(BaseModel):
    receipt: str = Field(max_length=128)


@public.get("/status")
async def signup_status(
    session: SessionDep, client: ClientDep, settings: SettingsDep
) -> SignupStatusOut:
    return await _service(session, client, settings).status()


@public.get("/codes/{code}")
async def check_code(
    code: str, request: Request, session: SessionDep, client: ClientDep, settings: SettingsDep
) -> CodeCheckOut:
    """→ {code, available, reason}：只回答能不能用、为什么不能用。"""
    return await _service(session, client, settings).check_code(code[:64], _client_ip(request))


@public.post("", status_code=201)
async def register(
    body: SignupIn,
    request: Request,
    session: SessionDep,
    client: ClientDep,
    settings: SettingsDep,
) -> SignedUpOut:
    """→ {status, tenant_code, tenant_name, account, receipt}。status = READY / DONE 时用刚填的
    账号密码登录即可；OPENING 时凭回执隔几秒查一次结果。"""
    form = SignupForm(
        company_name=body.company_name,
        code=body.code,
        admin_name=body.admin_name,
        account=body.account,
        password=body.password.get_secret_value(),
        accept_terms=body.accept_terms,
    )
    return await _service(session, client, settings).register(form, _client_ip(request))


@public.post("/result")
async def signup_result(
    body: ResultIn, session: SessionDep, client: ClientDep, settings: SettingsDep
) -> SignupResultOut:
    return await _service(session, client, settings).result(body.receipt)


# ───────────────────────────── 运营人员


class SettingsIn(BaseModel):
    enabled: bool | None = None
    plan: dict[str, Any] | None = None
    limits: dict[str, Any] | None = None
    reserved_codes: list[str] | None = None
    terms_url: str | None = None
    #: 读到的版本号：别人先改过就拒绝
    version: int


@router.get("/settings")
async def get_settings_(
    _: TenantReadDep, session: SessionDep, client: ClientDep, settings: SettingsDep
) -> SignupSettingsOut:
    return await _service(session, client, settings).settings()


@router.put("/settings")
async def put_settings(
    body: SettingsIn,
    p: TenantWriteDep,
    session: SessionDep,
    client: ClientDep,
    settings: SettingsDep,
) -> SignupSettingsOut:
    changes = body.model_dump(exclude_unset=True, exclude={"version"})
    return await _service(session, client, settings).update_settings(changes, body.version, p.who)


@router.get("/records")
async def records(
    _: TenantReadDep,
    session: SessionDep,
    client: ClientDep,
    settings: SettingsDep,
    ip: str | None = None,
    before: datetime | None = None,
    limit: int = 50,
) -> list[SignupRecordOut]:
    return await _service(session, client, settings).records(ip=ip, before=before, limit=limit)
