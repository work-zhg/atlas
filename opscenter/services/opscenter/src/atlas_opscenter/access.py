from __future__ import annotations

import logging
import time
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import httpx
from atlas_base import spelled
from atlas_jobs import Job, JobContext, NoParams
from atlas_ucclient import (
    AuthzSnapshot,
    Fault,
    Level,
    UserCenterClient,
    UserCenterFault,
    identity_headers,
)

from .audit import Who
from .errors import Forbidden, Unauthorized, Upstream
from .gateway import (
    CallFailed,
    OpsClient,
    ProxyRule,
    SystemEntry,
    SystemRegistry,
    stamp_of,
)
from .gateway_api import OpsGateway
from .i18n import t

__all__ = [
    "AUDIT_OP",
    "TENANT_MODULE",
    "AccessPolicy",
    "AuthzSnapshotClient",
    "CatalogSync",
    "Level",
    "ModuleCatalog",
    "ModuleGrants",
    "OpsModule",
    "OpsPrincipal",
    "PrincipalResolver",
    "required_level",
]

logger = logging.getLogger(__name__)

APP_CODE = "opscenter"
TENANT_MODULE = "OpsTenant"
AUDIT_OP = "ops:audit"
_AUDIT = t("audit.name")
_VIEW_AUDIT = t("audit.view")
_LEVELS = t("module.levels")


def _named(name: str, description: str) -> dict[str, Any]:
    said = spelled(name=name, description=description)
    return {"name": name, "description": description, "translations": said}


@dataclass(frozen=True)
class OpsModule:
    code: str
    name: str
    system: str | None = None


class ModuleCatalog:
    def __init__(self, registry: SystemRegistry) -> None:
        self._tenant = OpsModule(TENANT_MODULE, t("module.tenant"))
        self._systems = {
            e.code: OpsModule(e.module_code, t("module.system", system=e.name), e.code)
            for e in registry.all()
        }
        codes = [self._tenant.code, *(m.code for m in self._systems.values())]
        if len(set(codes)) != len(codes):
            raise ValueError(f"运营模块的数据编码有重复：{codes}")

    def all(self) -> list[OpsModule]:
        return [self._tenant, *self._systems.values()]

    def tenant(self) -> OpsModule:
        return self._tenant

    def of_system(self, code: str) -> OpsModule:
        return self._systems[code]

    def for_proxy(self, entry: SystemEntry, rule: ProxyRule) -> OpsModule:
        return self._tenant if rule.tenant_module else self.of_system(entry.code)


def required_level(entry: SystemEntry, method: str, path: str) -> Level:
    from .gateway import owner_only

    if method.upper() == "GET":
        return Level.READ
    return Level.OWNER if owner_only(entry, method, path) else Level.WRITE


@dataclass(frozen=True)
class ModuleGrants:
    levels: Mapping[str, Level] = field(default_factory=dict)

    def level(self, module: OpsModule) -> Level:
        return self.levels.get(module.code, Level.NONE)

    def visible(self, modules: Iterable[OpsModule]) -> list[OpsModule]:
        return [m for m in modules if self.level(m) > Level.NONE]


@dataclass(frozen=True)
class OpsPrincipal:
    user_uuid: UUID
    tenant_uuid: UUID
    name: str
    grants: ModuleGrants = field(default_factory=ModuleGrants)
    operations: frozenset[str] = frozenset()

    @property
    def who(self) -> Who:
        return Who(self.user_uuid, self.name)


class AccessPolicy:
    @classmethod
    def require(cls, principal: OpsPrincipal, module: OpsModule, need: Level) -> None:
        if principal.grants.level(module) < need:
            raise Forbidden(
                "MODULE_FORBIDDEN",
                t("access.levelNeeded", module_name=module.name, need=need.text),
                module=module.code,
                need=need.name,
            )

    @staticmethod
    def require_op(principal: OpsPrincipal, code: str) -> None:
        if code not in principal.operations:
            raise Forbidden(
                "PERMISSION_DENIED", t("access.operationMissing", code=code), missing=[code]
            )


def _error(fault: UserCenterFault) -> Exception:
    if fault.kind is Fault.UNAVAILABLE:
        return Upstream("UC_UNAVAILABLE", t("access.usercenterDown"))
    return _not_operator()


def _not_operator() -> Forbidden:
    return Forbidden("NOT_OPERATOR", t("access.notOperator"))


class AuthzSnapshotClient:
    def __init__(
        self,
        address: Callable[[], str],
        *,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = UserCenterClient(
            address, app_name=t("app.name"), to_error=_error, timeout=timeout, transport=transport
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def _as(self, uid: UUID, tid: UUID) -> UserCenterClient:
        return self._client.acting(identity_headers(APP_CODE, tid, uid))

    async def snapshot(self, uid: UUID, tid: UUID) -> AuthzSnapshot:
        return await self._as(uid, tid).authz(uid)

    async def type_levels(
        self, uid: UUID, tid: UUID, data_codes: Collection[str]
    ) -> dict[str, Level]:
        found = await self._as(uid, tid).type_levels(data_codes, uid)
        return {code: Level.of(level) for code, level in found.items()}


class PrincipalResolver:
    def __init__(self, uc: AuthzSnapshotClient, catalog: ModuleCatalog, cache_s: float) -> None:
        self.uc = uc
        self.catalog = catalog
        self.cache_s = cache_s
        self._cache: dict[tuple[UUID, UUID], tuple[float, OpsPrincipal]] = {}

    async def resolve(self, headers: Any) -> OpsPrincipal:
        try:
            uid = UUID(headers.get("x-uid") or "")
            tid = UUID(headers.get("x-tenant-id") or "")
        except ValueError as exc:
            raise Unauthorized("NOT_LOGGED_IN", t("common.signInFirst")) from exc
        hit = self._cache.get((uid, tid))
        if hit and hit[0] > time.monotonic():
            return hit[1]
        snap = await self.uc.snapshot(uid, tid)
        if not snap.can_access or snap.tenant != tid:
            raise _not_operator()
        levels = await self.uc.type_levels(uid, tid, [m.code for m in self.catalog.all()])
        p = OpsPrincipal(uid, tid, snap.name, ModuleGrants(levels), snap.operations)
        if len(self._cache) > 5000:
            self._cache.clear()
        self._cache[(uid, tid)] = (time.monotonic() + self.cache_s, p)
        return p


class CatalogSync(Job):
    type = "opscenter.catalog_sync"
    description = t("job.catalogSync")

    def __init__(self, client: OpsClient, catalog: ModuleCatalog, home_url: str) -> None:
        self.client = client
        self.catalog = catalog
        self.home_url = home_url

    def spec(self) -> dict[str, Any]:
        return {
            **_named(t("app.name"), t("app.description")),
            "icon": "🛠",
            "home_url": self.home_url,
            "system_only": True,
            "operations": [
                {
                    "code": AUDIT_OP,
                    "module": _AUDIT,
                    "name": _VIEW_AUDIT,
                    "translations": spelled(module=_AUDIT, name=_VIEW_AUDIT),
                }
            ],
            "data_types": [{"code": m.code, **_named(m.name, _LEVELS)} for m in self.catalog.all()],
            "roles": [
                {
                    "code": "OPS_AUDITOR",
                    **_named(t("role.auditor"), t("role.auditorDescription")),
                    "operations": [AUDIT_OP],
                }
            ],
        }

    async def run(self) -> None:
        uc = OpsGateway(self.client).user_center(stamp_of(None, Who.system().name))
        app = await uc.upsert_app(APP_CODE, self.spec())
        # 逐个：只有系统租户会往下走，全平台就一个
        for tenant in await uc.tenants():
            if not tenant["is_system"]:
                continue
            apps = await uc.tenant_apps(tenant["id"])
            if any(a["app"]["id"] == app["id"] and a["enabled"] for a in apps):
                continue
            await uc.enable_app(tenant["id"], app["id"], True)
            logger.info("已给系统租户 %s 开通运营中心", tenant["code"])

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        try:
            await self.run()
        except CallFailed as exc:
            logger.warning("同步运营中心的应用目录失败：%s", exc.message)
