from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from atlas_tenancy import parse_tenant
from atlas_ucclient import BatchCache, Level, Snapshots

from ..errors import Conflict, Forbidden, NotFound, Unauthorized
from ..i18n import t
from .caller import Caller
from .rules import EditDecision, ProjectFacts, VisibleProjects, decide
from .usercenter import UserCenterGateway

__all__ = ["AccessControl", "not_editable"]


def not_editable(decision: EditDecision) -> Exception:
    assert decision.reason is not None
    return Conflict("NOT_EDITABLE", decision.reason.text, reason=decision.reason.value)


class AccessControl:
    def __init__(self, uc: UserCenterGateway, *, ttl_s: float, create_operation: str) -> None:
        self.uc = uc
        self._ttl_s = ttl_s
        self._create = create_operation
        self._visible: BatchCache[tuple[str, UUID], VisibleProjects] = BatchCache()
        self._authz = Snapshots(ttl_s)

    async def caller(self, headers: Mapping[str, str]) -> Caller:
        uid = (headers.get("x-uid") or "").strip()
        auth_uid = (headers.get("x-auth-uid") or "").strip() or uid
        tenant = parse_tenant(headers.get("x-tenant-id"))
        if not uid or tenant is None:
            raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst"))
        try:
            snapshot = await self._authz.of(self.uc.acting(auth_uid, tenant), auth_uid, tenant)
        except NotFound as exc:
            raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst")) from exc
        if snapshot.disabled:
            raise Unauthorized("ACCOUNT_DISABLED", t("common.accountDisabled"))
        if snapshot.tenant != tenant:
            raise Unauthorized("TENANT_MISMATCH", t("access.tenantMismatch"))
        if not snapshot.can_access:
            raise Forbidden("APP_FORBIDDEN", t("access.noPermission"))
        return Caller(tenant, uid, auth_uid, snapshot)

    async def visible(self, caller: Caller, *, agent_uid: str | None = None) -> VisibleProjects:
        mine = await self._accessible(caller.auth_uid, caller.tenant_uuid)
        if agent_uid is None or agent_uid == caller.auth_uid:
            return mine
        return mine.shared_with(await self._accessible(agent_uid, caller.tenant_uuid))

    async def _accessible(self, uid: str, tenant: UUID) -> VisibleProjects:
        return await self._visible.get((uid, tenant), self._ttl_s, lambda: self.uc.accessible(uid))

    async def require_view(self, caller: Caller, project: ProjectFacts) -> Level:
        seen = await self.visible(caller)
        if not seen.sees(project):
            self.forget(caller)
            seen = await self.visible(caller)
            if not seen.sees(project):
                raise NotFound("PROJECT_NOT_FOUND", t("project.missing"))
        return seen.level(project.project_uuid)

    async def edit(self, caller: Caller, project: ProjectFacts) -> EditDecision:
        level = await self.uc.level(project.project_uuid, caller.auth_uid)
        return decide(project, level)

    async def require_edit(self, caller: Caller, project: ProjectFacts) -> Level:
        decision = await self.edit(caller, project)
        if not decision.allowed:
            raise not_editable(decision)
        return decision.level

    async def require_owner(self, caller: Caller, project: ProjectFacts) -> None:
        if await self.uc.level(project.project_uuid, caller.auth_uid) < Level.OWNER:
            raise Forbidden("OWNER_ONLY", t("access.ownerOnly"))

    def can_create(self, caller: Caller) -> bool:
        return self._create in caller.snapshot.operations

    def require_create(self, caller: Caller) -> None:
        if not self.can_create(caller):
            raise Forbidden("CREATE_FORBIDDEN", t("access.cannotCreate"))

    def forget(self, caller: Caller) -> None:
        self._visible.forget((caller.auth_uid, caller.tenant_uuid))

    def forget_all(self) -> None:
        self._visible.clear()
