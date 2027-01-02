from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager, nullcontext
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_base import said
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..access.authorization import Authorization
from ..access.holder import HolderCheck, HolderInactive
from ..access.identity import use_outbound
from ..access.key_access import AccessCache, KeyAccess
from ..access.usercenter import UserCenter
from ..audit import AuditLog
from ..catalog.health import CallHealth
from ..catalog.repository import ServiceRepository
from ..db.models import AnyService, AnyTool, ApiKey, McpService
from ..errors import Unavailable
from ..i18n import t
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
    tenant: UUID
    grant: IdentityGrant | None = None
    holder: str | None = None
    audit: Mapping[str, str] = field(default_factory=dict)
    pass_identity: bool = True

    def headers(self) -> dict[str, str]:
        if not self.pass_identity:
            return {}
        out = {**self.audit, "X-Tenant-Id": str(self.tenant)}
        if self.grant is not None:
            out |= {"X-Auth-Uid": self.grant.auth_uid, "X-Uid": self.grant.uid}
            if self.grant.thread:
                out["X-Thread-Id"] = self.grant.thread
        elif self.holder is not None:
            out |= {"X-Auth-Uid": self.holder, "X-Uid": self.holder}
        return out


@dataclass
class Caller:
    service: AnyService
    key: ApiKey
    access: KeyAccess | None
    holder: str | None = None
    audit: dict[str, str] = field(default_factory=dict)
    grant: IdentityGrant | None = None

    def allows(self, tool: str) -> bool:
        return self.access is None or self.access.allows(self.service.name, tool)

    def identity(self) -> CallerIdentity:
        return CallerIdentity(
            tenant=self.key.tenant_uuid,
            grant=self.grant,
            holder=self.holder,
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
        self._holders = HolderCheck(uc)
        self._health = CallHealth(sessionmaker)

    def _authorization(self, session: AsyncSession) -> Authorization:
        return Authorization(session, self._uc, self._cache, ServiceRepository(session))

    async def admit(
        self,
        service: str,
        secret: str | None,
        *,
        audit: Mapping[str, str] | None = None,
        grant: str | None = None,
    ) -> Caller:
        if secret is None:
            raise Rejection(
                Reason.KEY_MISSING,
                t("call.keyMissing"),
            )
        async with self._sessions() as session:
            with TenantScope.system(SystemReason.CREDENTIAL):
                keys = ApiKeys(session, self._authorization(session))
                key = await keys.authenticate(secret)
            if key is None:
                raise Rejection(Reason.KEY_INVALID, t("call.keyInvalid"))
            personal = key.key_type == "user"
            identity = None if personal or not grant else self._verified(grant, key)
            with TenantScope.enter(key.tenant_uuid):
                svc = await ServiceRepository(session).find(service)
        if svc is None:
            raise Rejection(Reason.SERVICE_NOT_FOUND, t("call.serviceMissing", service=service))
        if svc.status != "enabled":
            raise Rejection(Reason.SERVICE_DISABLED, t("call.serviceDisabled", service=service))
        CallTrace.mark(service=service, key_id=str(key.uuid), key_type=key.key_type)
        with TenantScope.enter(key.tenant_uuid):
            use_outbound(None)
            access = await self._access(key, service) if svc.visibility == "private" else None
            await self._require_holder(key)
        holder = str(key.user_uuid) if personal else None
        return Caller(svc, key, access, holder, dict(audit or {}), identity)

    def _verified(self, grant: str, key: ApiKey) -> IdentityGrant:
        try:
            return verify_grant(self._grant_secret, grant, tenant=key.tenant_uuid)
        except GrantInvalid as exc:
            raise Rejection(Reason.GRANT_INVALID, t("identity.invalid", exc=exc)) from exc

    async def _access(self, key: ApiKey, service: str) -> KeyAccess:
        try:
            async with self._sessions() as session:
                access = (await self._authorization(session).accesses([key]))[key.uuid]
        except Unavailable as exc:
            raise Rejection(
                Reason.AUTHZ_UNAVAILABLE,
                t("call.accessUnknown", service=service),
            ) from exc
        if not access.touches(service):
            raise Rejection(
                Reason.FORBIDDEN,
                t("call.serviceForbidden", service=service),
                key_id=str(key.uuid),
            )
        return access

    async def _require_holder(self, key: ApiKey) -> None:
        try:
            await self._holders.require(key)
        except HolderInactive as exc:
            raise Rejection(Reason.HOLDER_INACTIVE, said(exc), key_id=str(key.uuid)) from exc
        except Unavailable as exc:
            raise Rejection(Reason.AUTHZ_UNAVAILABLE, t("call.holderUnknown")) from exc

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
                Reason.TOOL_UNKNOWN, t("call.toolMissing", service=svc.name, name=name), tool=name
            )
        if not caller.allows(name):
            raise Rejection(
                Reason.FORBIDDEN,
                t("call.toolForbidden", service=svc.name, name=name),
                tool=name,
                key_id=str(caller.key.uuid),
            )
        return await self._run(svc, tool, arguments, caller.identity())

    async def try_out(
        self, svc: McpService, name: str, arguments: Mapping[str, Any], *, by: str
    ) -> dict[str, Any]:
        CallTrace.mark(service=svc.name, tool=name)
        async with self._catalog(svc) as catalog:
            tool = await catalog.tool(svc, name)
        who = CallerIdentity(tenant=svc.tenant_uuid, holder=by, pass_identity=svc.pass_identity)
        outcome = "ok"
        try:
            result = await self._run(svc, tool, arguments, who)
            outcome = "tool_error" if result.get("isError") else "ok"
            return result
        except Rejection as exc:
            outcome = exc.reason.value
            raise
        finally:
            await self._record_trial(svc, name, by, outcome)

    async def _record_trial(self, svc: McpService, tool: str, by: str, outcome: str) -> None:
        with TenantScope.enter(svc.tenant_uuid):
            async with self._sessions() as session:
                target = f"{svc.name}/{tool}"
                AuditLog.record(
                    session, actor=by, action="tool.try", target=target, outcome=outcome
                )
                await session.commit()

    async def _run(
        self,
        svc: AnyService,
        tool: AnyTool,
        arguments: Mapping[str, Any],
        who: CallerIdentity,
    ) -> dict[str, Any]:
        name = tool.name
        problem = ArgumentCheck.check(tool.input_schema, arguments)
        if problem is not None:
            raise Rejection(Reason.INVALID_PARAMS, problem, tool=name)
        try:
            result = await self._upstream.call(
                svc.upstream_spec(), tool.binding(), arguments, who.headers()
            )
        except InvalidArguments as exc:
            raise Rejection(
                Reason.INVALID_PARAMS, t("call.badArguments", exc=exc), tool=name
            ) from exc
        except UpstreamError as exc:
            await self._health.succeeded(svc)
            raise Rejection(
                Reason.UPSTREAM_ERROR,
                t("call.upstreamError", service=svc.name, message=exc.message),
                forwarded=True,
                tool=name,
                upstream_code=exc.code,
            ) from exc
        except UpstreamUnavailable as exc:
            logger.warning("MCP 服务 %s 的上游不可用：%s", svc.name, exc)
            await self._health.failed(svc, exc.problem)
            raise Rejection(
                Reason.UPSTREAM_UNAVAILABLE,
                t("call.unavailable", service=svc.name),
                forwarded=exc.sent,
                tool=name,
            ) from exc
        await self._health.succeeded(svc)
        CallTrace.mark(outcome="tool_error" if result.get("isError") else "ok")
        return result
