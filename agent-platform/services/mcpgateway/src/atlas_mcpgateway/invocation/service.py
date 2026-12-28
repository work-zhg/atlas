from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_tenancy import SystemReason, TenantScope, tenant_headers
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..access.authorization import Authorization
from ..access.identity import use_outbound
from ..access.key_access import AccessCache, KeyAccess
from ..access.usercenter import UserCenter
from ..catalog.repository import ServiceRepository
from ..db.models import AnyService, AnyTool, ApiKey
from ..errors import Unavailable
from ..keys.service import ApiKeys
from ..upstream import InvalidArguments, UpstreamError, UpstreamUnavailable
from ..upstream.gateway import UpstreamGateway
from .arguments import ArgumentCheck
from .grant import GrantInvalid, IdentityGrant
from .grant import verify as verify_grant
from .rejection import Reason, Rejection
from .trace import CallTrace

logger = logging.getLogger(__name__)

__all__ = ["Caller", "CallerIdentity", "ToolInvocation"]


@dataclass(frozen=True)
class CallerIdentity:
    key_uid: str
    grant: IdentityGrant | None = None
    user_uid: str | None = None
    tenant: UUID | None = None
    audit: Mapping[str, str] = field(default_factory=dict)
    pass_identity: bool = True

    def headers(self) -> dict[str, str]:
        if not self.pass_identity:
            return {}
        if self.grant is not None:
            auth, uid = self.grant.auth_uid, self.grant.uid
        else:
            auth, uid = self.key_uid, self.user_uid or self.key_uid
        out = {"X-Auth-Uid": auth, "X-Uid": uid}
        if self.tenant is not None:
            out["X-Tenant-Id"] = str(self.tenant)
        if self.grant is not None and self.grant.thread:
            out["X-Thread-Id"] = self.grant.thread
        return {**out, **self.audit}


@dataclass
class Caller:
    service: AnyService
    key: ApiKey
    access: KeyAccess | None
    user_uid: str | None
    audit: dict[str, str] = field(default_factory=dict)
    grant: IdentityGrant | None = None

    def allows(self, tool: str) -> bool:
        return self.access is None or self.access.allows(self.service.name, tool)

    def identity(self) -> CallerIdentity:
        return CallerIdentity(
            key_uid=str(self.key.subject_uid),
            grant=self.grant,
            user_uid=self.user_uid,
            tenant=self.key.tenant_uuid,
            audit=self.audit,
            pass_identity=self.service.pass_identity,
        )


class ToolInvocation:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        uc: UserCenter,
        cache: AccessCache,
        upstream: UpstreamGateway,
        *,
        grant_secret: str = "",
    ) -> None:
        self._sessions = sessionmaker
        self._uc = uc
        self._cache = cache
        self._upstream = upstream
        self._grant_secret = grant_secret

    def _authorization(self, session: AsyncSession) -> Authorization:
        return Authorization(session, self._uc, self._cache, ServiceRepository(session))

    async def admit(
        self,
        service: str,
        secret: str | None,
        *,
        user_uid: str | None,
        audit: Mapping[str, str] | None = None,
        grant: str | None = None,
        key: ApiKey | None = None,
    ) -> Caller:
        if key is None and secret is None:
            raise Rejection(
                Reason.KEY_MISSING,
                "缺少 API Key：请求头要带 Authorization: Bearer <MCP 网关的 API Key>",
            )
        identity: IdentityGrant | None = None
        async with self._sessions() as session:
            if key is not None:
                key = key if key.status == "active" else None
            elif secret is not None:
                with TenantScope.system(SystemReason.CREDENTIAL):
                    keys = ApiKeys(session, self._authorization(session))
                    key = await keys.authenticate(secret)
            if key is None:
                raise Rejection(Reason.KEY_INVALID, "API Key 无效或已停用")
            if grant:
                try:
                    identity = verify_grant(self._grant_secret, grant, tenant=key.tenant_uuid)
                except GrantInvalid as exc:
                    raise Rejection(Reason.GRANT_INVALID, f"身份凭据无效：{exc}") from exc
            with TenantScope.enter(key.tenant_uuid):
                svc = await ServiceRepository(session).find(service)
        with TenantScope.enter(key.tenant_uuid):
            if svc is None:
                raise Rejection(Reason.SERVICE_NOT_FOUND, f"MCP 服务 {service} 不存在")
            if svc.status != "enabled":
                raise Rejection(Reason.SERVICE_DISABLED, f"MCP 服务 {service} 已被停用")
            CallTrace.mark(service=service, key_uid=str(key.subject_uid), key_type=key.key_type)
            access: KeyAccess | None = None
            if svc.visibility == "private":
                access = await self._access(key, service)
        holder = str(key.user_uuid) if key.key_type == "user" else (user_uid or None)
        return Caller(svc, key, access, holder, dict(audit or {}), identity)

    async def _access(self, key: ApiKey, service: str) -> KeyAccess:
        subject = str(key.subject_uid)
        use_outbound({"X-Uid": subject, "X-Auth-Uid": subject, **tenant_headers(key.tenant_uuid)})
        try:
            access = await self._cache.get(subject)
        except Unavailable as exc:
            raise Rejection(
                Reason.AUTHZ_UNAVAILABLE,
                f"暂时无法确认 MCP 服务 {service} 的授权（用户中心不可用），请稍后重试",
            ) from exc
        if not access.touches(service):
            raise Rejection(
                Reason.FORBIDDEN,
                f"这把 API Key 没有被授权使用 MCP 服务 {service}，请联系服务所有者或 MCP 管理员",
                key_uid=subject,
            )
        return access

    @asynccontextmanager
    async def _catalog(self, svc: AnyService) -> AsyncIterator[ServiceRepository]:
        scope = nullcontext() if svc.platform else TenantScope.enter(svc.tenant_uuid)  # type: ignore[union-attr]
        with scope:
            async with self._sessions() as session:
                yield ServiceRepository(session)

    async def visible_tools(self, caller: Caller) -> list[AnyTool]:
        async with self._catalog(caller.service) as catalog:
            tools = await catalog.tools(caller.service)
        return [t for t in tools if t.callable() and caller.allows(t.name)]

    async def execute(
        self, caller: Caller, name: str, arguments: Mapping[str, Any]
    ) -> dict[str, Any]:
        svc = caller.service
        CallTrace.mark(tool=name)
        async with self._catalog(svc) as catalog:
            tool = await catalog.find_tool(svc, name)
        if tool is None or not tool.callable():
            raise Rejection(
                Reason.TOOL_UNKNOWN, f"MCP 服务 {svc.name} 上没有可用的工具 {name}", tool=name
            )
        if not caller.allows(name):
            raise Rejection(
                Reason.FORBIDDEN,
                f"这把 API Key 没有被授权使用 {svc.name} · {name}，请联系服务所有者或 MCP 管理员",
                tool=name,
                key_uid=str(caller.key.subject_uid),
            )
        problem = ArgumentCheck.check(tool.input_schema, arguments)
        if problem is not None:
            raise Rejection(Reason.INVALID_PARAMS, problem, tool=name)
        try:
            result = await self._upstream.call(
                svc.upstream_spec(), tool.binding(), arguments, caller.identity().headers()
            )
        except InvalidArguments as exc:
            raise Rejection(Reason.INVALID_PARAMS, f"参数转不成请求消息：{exc}", tool=name) from exc
        except UpstreamError as exc:
            raise Rejection(
                Reason.UPSTREAM_ERROR,
                f"MCP 服务 {svc.name} 的上游返回错误：{exc.message}",
                forwarded=True,
                tool=name,
                upstream_code=exc.code,
            ) from exc
        except UpstreamUnavailable as exc:
            logger.warning("MCP 服务 %s 的上游不可用：%s", svc.name, exc)
            raise Rejection(
                Reason.UPSTREAM_UNAVAILABLE,
                f"MCP 服务 {svc.name} 暂时不可用，请稍后重试",
                tool=name,
            ) from exc
        CallTrace.mark(outcome="tool_error" if result.get("isError") else "ok")
        return result
