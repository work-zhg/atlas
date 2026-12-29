from __future__ import annotations

import secrets
from typing import Any, TypedDict

from atlas_base import LOCALES
from atlas_servicekit import Said
from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel

from .. import assembly
from ..access.credential import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    LOCALE_COOKIE,
    REFRESH_COOKIE,
    check_csrf,
)
from ..access.principal import Carrier
from ..auth.login import Issued, LoginService
from ..auth.logs import LoginLogs
from ..auth.tokens import JwksOut, TokenError, keyring
from ..catalog.apps import AppCatalog
from ..catalog.enablement import AppEnablement
from ..catalog.menus import MenuNode
from ..common import Page
from ..db.models import User
from ..directory.languages import Languages
from ..directory.password_policy import PasswordPolicy
from ..directory.people import People, user_brief
from ..errors import UCError
from ..kernel.tenancy import platform_scope
from ..states import UserType
from ..tenants.directory import sole_tenant
from .deps import PrincipalDep, SessionDep, SettingsDep
from .views import AppOut, LoginLogOut, ManagerOut, UserOut, app_view, login_log_view, user_view

router = APIRouter(prefix="/api/v1", tags=["auth"])


class LoginBody(BaseModel):
    account: str
    password: str
    tenant: str | None = None
    timezone: str | None = None


class PasswordBody(BaseModel):
    old_password: str
    new_password: str


class MeBody(BaseModel):
    email: str | None = None
    phone: str | None = None
    locale: str | None = None
    timezone: str | None = None


def _client_ip(request: Request) -> str | None:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()[:45]
    return request.client.host if request.client else None


def _cookie_paths(settings: Any) -> tuple[str, str]:
    return "/", f"{settings.cookie_path_prefix.rstrip('/')}/api/v1/auth"


def _set_session_cookies(
    response: Response, settings: Any, access: str, refresh: str | None, *, csrf: bool
) -> None:
    root, refresh_path = _cookie_paths(settings)
    max_age = settings.refresh_days * 86400
    response.set_cookie(
        ACCESS_COOKIE,
        access,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path=root,
    )
    if refresh is not None:
        response.set_cookie(
            REFRESH_COOKIE,
            refresh,
            max_age=max_age,
            httponly=True,
            secure=settings.cookie_secure,
            samesite="strict",
            path=refresh_path,
        )
    if csrf:
        response.set_cookie(
            CSRF_COOKIE,
            secrets.token_urlsafe(24),
            max_age=max_age,
            httponly=False,
            secure=settings.cookie_secure,
            samesite="lax",
            path=root,
        )


def _set_locale_cookie(response: Response, settings: Any, user: User) -> None:
    response.set_cookie(
        LOCALE_COOKIE,
        Languages(settings).of(user),
        max_age=365 * 86400,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path=_cookie_paths(settings)[0],
    )


def _clear_session_cookies(response: Response, settings: Any) -> None:
    root, refresh_path = _cookie_paths(settings)
    for name in (ACCESS_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path=root)
    response.delete_cookie(REFRESH_COOKIE, path=refresh_path)


async def _login(body: LoginBody, request: Request, session: Any, settings: Any) -> Issued:
    svc = LoginService(session, settings)
    try:
        return await svc.login(
            body.account, body.password, _client_ip(request), body.tenant, body.timezone
        )
    except UCError:
        await session.commit()
        raise


class TokensOut(TypedDict):
    access_token: str
    token_type: str
    expires_in: int
    refresh_token: str
    refresh_expires_in: int
    must_change_password: bool
    locale: str


def _tokens_view(issued: Issued, settings: Any) -> TokensOut:
    return {
        "access_token": issued.access_token,
        "token_type": "Bearer",
        "expires_in": settings.access_minutes * 60,
        "refresh_token": issued.refresh_token,
        "refresh_expires_in": settings.refresh_days * 86400,
        "must_change_password": issued.must_change_password,
        "locale": Languages(settings).of(issued.user),
    }


class LoginOut(TypedDict):
    must_change_password: bool


@router.post("/auth/login")
async def login(
    body: LoginBody,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> LoginOut:
    """Web 登录：令牌写进 Cookie。凭据不对一律 401（触发锁定的那一次也是）。"""
    issued = await _login(body, request, session, settings)
    _set_session_cookies(response, settings, issued.access_token, issued.refresh_token, csrf=True)
    _set_locale_cookie(response, settings, issued.user)
    return {"must_change_password": issued.must_change_password}


@router.post("/auth/refresh")
async def refresh(
    request: Request, response: Response, session: SessionDep, settings: SettingsDep
) -> LoginOut:
    """Web 刷新：用 uc_refresh 换一对新的（每次都轮换）。401 = 要重新登录。

    ★ 前端单飞：同一时刻多个请求撞上 401 只刷新一次，刷新成功后重放原请求。
    """
    check_csrf(request)
    try:
        issued = await LoginService(session, settings).refresh(request.cookies.get(REFRESH_COOKIE))
    except UCError:
        await session.commit()
        raise
    _set_session_cookies(response, settings, issued.access_token, issued.refresh_token, csrf=False)
    _set_locale_cookie(response, settings, issued.user)
    return {"must_change_password": issued.must_change_password}


@router.post("/auth/token")
async def token_login(
    body: LoginBody, request: Request, session: SessionDep, settings: SettingsDep
) -> TokensOut:
    """手机登录：令牌用 JSON 返回（App 存安全存储），不写 Cookie。和 Web 登录共用签发逻辑。"""
    return _tokens_view(await _login(body, request, session, settings), settings)


class RefreshBody(BaseModel):
    refresh_token: str


@router.post("/auth/token/refresh")
async def token_refresh(body: RefreshBody, session: SessionDep, settings: SettingsDep) -> TokensOut:
    """手机刷新：换一对新的（每次都轮换）。401 = 要重新登录。"""
    try:
        issued = await LoginService(session, settings).refresh(body.refresh_token)
    except UCError:
        await session.commit()
        raise
    return _tokens_view(issued, settings)


@router.post("/auth/token/revoke")
async def token_revoke(
    body: RefreshBody, session: SessionDep, settings: SettingsDep
) -> dict[str, bool]:
    """手机退出登录：作废这个刷新令牌。

    它的访问令牌在网关最多再用 15 分钟；用户中心自己的接口立刻不认。
    """
    await LoginService(session, settings).logout(body.refresh_token)
    return {"ok": True}


@router.get("/auth/jwks")
async def jwks(response: Response, settings: SettingsDep) -> JwksOut:
    """验签公钥集：网关的公钥环每 5 分钟经内部 Ingress 拉一次。"""
    response.headers["Cache-Control"] = "public, max-age=300"
    return keyring(settings).jwks()


@router.post("/auth/logout")
async def logout(
    request: Request, response: Response, session: SessionDep, settings: SettingsDep
) -> dict[str, bool]:
    """Web 登出：作废这次登录的刷新令牌，清掉 Cookie。刷新 Cookie 不在时按访问令牌里的会话作废。"""
    sid = None
    access = request.cookies.get(ACCESS_COOKIE)
    if access:
        try:
            sid = keyring(settings).verify(access).session_uuid
        except TokenError:
            sid = None
    await LoginService(session, settings).logout(
        request.cookies.get(REFRESH_COOKIE),
        session_uuid=sid,
    )
    _clear_session_cookies(response, settings)
    return {"ok": True}


class PasswordRules(TypedDict):
    min_len: int
    need_upper: bool
    need_digit: bool
    need_symbol: bool


class PasswordPolicyOut(TypedDict):
    password_policy: Said
    password_rules: PasswordRules


class MyProfile(UserOut):
    dept_path: list[str]
    locale: str
    timezone: str


class MyTenant(TypedDict):
    id: str
    code: str
    name: str


class MeOut(PasswordPolicyOut):
    user: MyProfile
    must_change_password: bool
    first_login: bool
    manager: ManagerOut | None
    permissions: list[str]
    menus: list[MenuNode]
    tenant: MyTenant


@router.get("/auth/me")
async def me(principal: PrincipalDep, session: SessionDep, settings: SettingsDep) -> MeOut:
    u = principal.user
    org = assembly.org(session, principal.actor)
    path = await org.path_names(await org.get(u.dept_uuid)) if u.dept_uuid else []
    manager, source = await org.manager_of(u)
    return {
        "user": {
            **user_view(u, principal.credential),
            "dept_path": path,
            "locale": Languages(settings).of(u),
            "timezone": Languages.timezone_of(u),
        },
        "must_change_password": principal.credential.must_change_password,
        "first_login": u.activated_at is None,
        "manager": {**user_brief(manager), "source": source} if manager else None,
        "permissions": sorted(principal.operations),
        "menus": principal.menus,
        "tenant": {
            "id": str(principal.tenant.uuid),
            "code": principal.tenant.code,
            "name": principal.tenant.name,
        },
        **_password_policy(settings),
    }


def _password_policy(settings: Any) -> PasswordPolicyOut:
    return {
        "password_policy": PasswordPolicy(settings).text(),
        "password_rules": {
            "min_len": settings.password_min_len,
            "need_upper": settings.password_need_upper,
            "need_digit": settings.password_need_digit,
            "need_symbol": settings.password_need_symbol,
        },
    }


@router.get("/auth/password-policy")
async def password_policy(settings: SettingsDep) -> PasswordPolicyOut:
    """密码规则（不用登录）：自助注册页按它逐条打勾，和登录后改密是同一份。"""
    return _password_policy(settings)


@router.post("/auth/password")
async def change_password(
    body: PasswordBody,
    principal: PrincipalDep,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> dict[str, bool]:
    """改密：别的登录（会话）全部作废，保留这一个。浏览器顺手换一个 mcp=false 的访问令牌；
    手机拿刷新令牌换一次即可。"""
    await assembly.credentials(session, principal.actor, settings).change(
        principal.user,
        body.old_password,
        body.new_password,
        keep_session=principal.session_uuid,
    )
    if principal.carrier == Carrier.COOKIE:
        access = LoginService(session, settings).access_token(
            principal.user, principal.session_uuid, False
        )
        _set_session_cookies(response, settings, access, None, csrf=False)
    return {"ok": True}


@router.get("/me/login-logs")
async def my_login_logs(
    principal: PrincipalDep,
    session: SessionDep,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
) -> list[LoginLogOut]:
    """本人最近 90 天的登录记录（个人中心「账号安全」）；失败的也列出，便于本人发现异常。"""
    logs, _ = await LoginLogs(session).of(principal.user.uuid, Page(page, size))
    return [login_log_view(log) for log in logs]


@router.patch("/me")
async def update_me(
    body: MeBody,
    principal: PrincipalDep,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
) -> UserOut:
    """改自己的资料、语言、时区；只改传了的那几项。浏览器顺手换掉语言 Cookie。"""
    data = body.model_dump(exclude_unset=True)
    languages = Languages(settings)
    if "locale" in data:
        data["locale"] = languages.check(data["locale"])
    if "timezone" in data:
        data["timezone"] = languages.check_timezone(data["timezone"])
    u = await assembly.persons(session, principal.actor, settings).update_self(principal.user, data)
    if principal.carrier == Carrier.COOKIE:
        _set_locale_cookie(response, settings, u)
    return user_view(u, principal.credential)


class DirectoryUserOut(TypedDict):
    id: str
    name: str
    account: str
    dept: str | None
    user_type: UserType


@router.get("/directory/users")
async def directory_users(
    principal: PrincipalDep,
    session: SessionDep,
    q: str | None = None,
    limit: int = 20,
    digital: bool = False,
) -> list[DirectoryUserOut]:
    """通讯录：选人用（数据授权的 Owner 也要能选人），只含未停用用户与姓名、账号、部门名。

    digital=true：连数字员工一起（授权时可以选到它，部门名为空、带 user_type 供选人器分组）。
    """
    return [
        {
            "id": str(u.uuid),
            "name": u.name,
            "account": u.account,
            "dept": d,
            "user_type": UserType(u.user_type),
        }
        for u, d in await People(session).pick(q, digital=digital, limit=limit)
    ]


class DirectoryDeptOut(TypedDict):
    id: str
    parent_id: str | None
    name: str


@router.get("/directory/depts")
async def directory_depts(principal: PrincipalDep, session: SessionDep) -> list[DirectoryDeptOut]:
    """通讯录：部门树（选组织用），只含 id、上级、名称。"""
    return [
        {
            "id": str(d.uuid),
            "parent_id": str(d.parent_uuid) if d.parent_uuid else None,
            "name": d.name,
        }
        for d in await People(session).depts()
    ]


class SoleTenant(TypedDict):
    name: str


class TenantRequiredOut(TypedDict):
    required: bool
    tenant: SoleTenant | None


@router.get("/auth/tenant-required")
async def tenant_required(session: SessionDep) -> TenantRequiredOut:
    """登录页是否要显示企业代码：只有一个租户的部署不显示，改为展示这家企业的名称。

    ★ 多租户时 tenant 为空：不在登录前透露有哪些企业。
    """
    with platform_scope(session):
        sole = await sole_tenant(session)
        return {"required": sole is None, "tenant": {"name": sole.name} if sole else None}


class LocaleOut(TypedDict):
    code: str
    name: str


class LocalesOut(TypedDict):
    locales: list[LocaleOut]


@router.get("/auth/locales")
async def locales(settings: SettingsDep) -> LocalesOut:
    """开放了哪些语言（不用登录）：登录页、个人设置按它给选项，网关按它决定请求能用哪种语言。"""
    return {
        "locales": [
            {"code": code, "name": name}
            for code, name in LOCALES.items()
            if code in settings.open_locales
        ]
    }


@router.get("/me/apps")
async def my_apps(principal: PrincipalDep, session: SessionDep) -> list[AppOut]:
    apps = await AppCatalog(session, principal.actor).external(active_only=True)
    usable = await AppEnablement.on(session).accessible(principal.user, apps)
    return [app_view(a) for a in apps if a.uuid in usable]
