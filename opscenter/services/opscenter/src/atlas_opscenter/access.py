"""权限与审计（c4-model/opscenter/code-access.html、design-opscenter.html）。

运营中心不再有自己的账号和登录。运营人员是用户中心里「系统租户」的人：统一登录，请求经 API 网关验过
访问 JWT、写上 X-Uid、X-Tenant-Id 才进来。

    能不能进   用户中心的授权快照（运营中心这个应用标了「仅系统租户」：普通租户的人一律不可访问）
    能做什么   按模块：租户模块，加上每个登记的系统一个模块；每个模块在用户中心里是一个数据编码，
               系统租户的管理员给人授它的「全部」级别 —— 只读能看，读写能改，
               Owner 还能做不可恢复的操作
    跨模块的   只有查运营审计，要操作码 ops:audit（内置角色「运营审计员」）

★ 用户中心的结果按 (用户, 租户) 缓存 authz_cache_s 秒：收回授权、停用账号最长这么久生效。
★ 运营中心自己的应用目录（应用 opscenter、每个模块的数据编码、操作码、内置角色）随代码同步进用户中心
  （CatalogSync），授权仍由人在用户中心里做。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, ClassVar
from uuid import UUID

import httpx
from atlas_jobs import Job, JobContext, NoParams
from atlas_servicekit import internal_client

from .audit import Who
from .errors import Forbidden, Unauthorized, Upstream
from .gateway import CallFailed, Capability, OpsClient, SystemEntry, SystemRegistry, stamp_of
from .gateway_api import OpsGateway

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

#: 运营中心在用户中心里的应用编码（内网调开放接口时 X-Caller-App 写它）
APP_CODE = "opscenter"
#: 租户模块的数据编码（开通、停用、恢复、关闭租户，给租户开通应用）
TENANT_MODULE = "OpsTenant"
#: 跨模块的功能：查运营审计
AUDIT_OP = "ops:audit"


class Level(IntEnum):
    """模块级别，和用户中心数据权限的三级一一对应。"""

    NONE = 0
    #: 只读：看
    READ = 1
    #: 读写：日常变更
    WRITE = 2
    #: 再加不可恢复的操作（关闭租户、补发临时密码、轮换应用凭据、删目录里的东西）
    OWNER = 3

    @classmethod
    def parse(cls, value: Any) -> Level:
        return cls.__members__.get(str(value or "NONE").upper(), cls.NONE)


@dataclass(frozen=True)
class OpsModule:
    """运营中心的一个模块，也是用户中心里的一个数据编码。"""

    code: str
    name: str
    #: 对应的系统；租户模块为空
    system: str | None = None


class ModuleCatalog:
    """有哪些模块：租户模块，加上系统登记里的每个系统一个（数据编码写在登记里）。"""

    def __init__(self, registry: SystemRegistry) -> None:
        self._tenant = OpsModule(TENANT_MODULE, "租户运营")
        self._systems = {
            e.code: OpsModule(e.module_code, f"{e.name}运营", e.code) for e in registry.all()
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

    def for_proxy(self, entry: SystemEntry, path: str) -> OpsModule:
        """系统代理的请求属于哪个模块：一般是那个系统的；用户中心的 /tenants/… 是租户模块
        （改租户的名额、到期，给租户开通应用 —— 管租户的人做的事）。"""
        if entry.has(Capability.USER_CENTER) and path.startswith("/tenants"):
            return self._tenant
        return self.of_system(entry.code)


def required_level(entry: SystemEntry, method: str, path: str) -> Level:
    """系统代理的一个请求要什么级别：看要只读，改要读写；不可恢复的要 Owner。"""
    from .gateway import owner_only

    if method.upper() == "GET":
        return Level.READ
    return Level.OWNER if owner_only(entry, method, path) else Level.WRITE


@dataclass(frozen=True)
class ModuleGrants:
    """这个人在每个模块上的级别。没授的是 NONE：控制台不显示，接口 403。"""

    #: 模块的数据编码 → 级别
    levels: Mapping[str, Level] = field(default_factory=dict)

    def level(self, module: OpsModule) -> Level:
        return self.levels.get(module.code, Level.NONE)

    def visible(self, modules: Iterable[OpsModule]) -> list[OpsModule]:
        return [m for m in modules if self.level(m) > Level.NONE]


@dataclass(frozen=True)
class OpsPrincipal:
    """一个请求的运营人员：用户中心里系统租户的一个人。随调用写进 OperatorStamp 带给业务系统。"""

    user_uuid: UUID
    tenant_uuid: UUID
    name: str
    grants: ModuleGrants = field(default_factory=ModuleGrants)
    operations: frozenset[str] = frozenset()

    @property
    def who(self) -> Who:
        return Who(self.user_uuid, self.name)


class AccessPolicy:
    """唯一的判断规则：模块级别 ≥ 这个动作要的级别。跨模块的只有查运营审计，判操作码。"""

    _TEXT: ClassVar[dict[Level, str]] = {
        Level.READ: "只读",
        Level.WRITE: "读写",
        Level.OWNER: "Owner",
    }

    @classmethod
    def require(cls, principal: OpsPrincipal, module: OpsModule, need: Level) -> None:
        if principal.grants.level(module) < need:
            raise Forbidden(
                "MODULE_FORBIDDEN",
                f"你在「{module.name}」的权限不够（要{cls._TEXT[need]}）",
                module=module.code,
                need=need.name,
            )

    @staticmethod
    def require_op(principal: OpsPrincipal, code: str) -> None:
        if code not in principal.operations:
            raise Forbidden("PERMISSION_DENIED", f"缺少操作权限：{code}", missing=[code])


class AuthzSnapshotClient:
    """用户中心开放接口的客户端（和 Atlas、知识库同一套：内网请求头，调用方是运营中心这个应用）。"""

    def __init__(
        self,
        address: Callable[[], str],
        *,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        #: 地址每次现取（系统参数改了不用重启）
        self._address = address
        self._http = internal_client("usercenter", timeout=timeout, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _call(
        self, method: str, path: str, uid: UUID, tid: UUID, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        headers = {"X-Caller-App": APP_CODE, "X-Tenant-Id": str(tid), "X-Uid": str(uid)}
        try:
            r = await self._http.request(
                method, f"{self._address().rstrip('/')}/open/v1{path}", json=body, headers=headers
            )
        except httpx.HTTPError as exc:
            raise Upstream("UC_UNAVAILABLE", "用户中心暂时连不上") from exc
        if r.status_code >= 500:
            raise Upstream("UC_UNAVAILABLE", "用户中心暂时不可用")
        if r.status_code >= 400:
            # 没开通运营中心、租户不对、人不存在：一律当作「不是运营人员」
            raise Forbidden("NOT_OPERATOR", "你还没有开通运营中心（只有系统租户的人能用）")
        return r.json()  # type: ignore[no-any-return]

    async def snapshot(self, uid: UUID, tid: UUID) -> dict[str, Any]:
        return await self._call("GET", f"/users/{uid}/authz", uid, tid)

    async def type_levels(
        self, uid: UUID, tid: UUID, data_codes: Collection[str]
    ) -> dict[str, Level]:
        """这个人在每个编码上的「全部」级别，一次问全。还没同步进用户中心的编码（新登记的系统）
        当作没有授权。"""
        data = await self._call(
            "POST",
            "/data-permissions/type/batch",
            uid,
            tid,
            {"data_codes": list(data_codes), "user_id": str(uid)},
        )
        return {code: Level.parse(level) for code, level in data["levels"].items()}


class PrincipalResolver:
    """每个请求解析出运营人员：网关写的身份头 → 用户中心的授权快照和各模块的级别（缓存）。"""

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
            # 没有身份头 = 没经网关登录：控制台跳统一登录页
            raise Unauthorized("NOT_LOGGED_IN", "请先登录") from exc
        hit = self._cache.get((uid, tid))
        if hit and hit[0] > time.monotonic():
            return hit[1]
        snap = await self.uc.snapshot(uid, tid)
        if not snap.get("can_access") or snap.get("user", {}).get("tenant_id") != str(tid):
            raise Forbidden("NOT_OPERATOR", "你还没有开通运营中心（只有系统租户的人能用）")
        levels = await self.uc.type_levels(uid, tid, [m.code for m in self.catalog.all()])
        p = OpsPrincipal(
            uid,
            tid,
            snap["user"].get("name") or "",
            ModuleGrants(levels),
            frozenset(snap.get("permissions") or ()),
        )
        if len(self._cache) > 5000:
            self._cache.clear()
        self._cache[(uid, tid)] = (time.monotonic() + self.cache_s, p)
        return p


class CatalogSync(Job):
    """把运营中心自己的应用目录同步进用户中心，再给每个系统租户开通（只在还没开通时：开成全员可访问；
    之后范围由系统租户的管理员自己调）。按编码幂等，定时重跑：用户中心晚起来、新建了系统租户、
    新登记了系统，都会补上。只写目录，不写授权。"""

    type = "opscenter.catalog_sync"
    description = "把运营中心的应用目录（模块的数据编码等）同步进用户中心，给系统租户开通"

    def __init__(self, client: OpsClient, catalog: ModuleCatalog, home_url: str) -> None:
        self.client = client
        self.catalog = catalog
        self.home_url = home_url

    def spec(self) -> dict[str, Any]:
        return {
            "name": "运营中心",
            "description": "管平台本身：租户的开通与关闭，各系统的运营。只能开给系统租户",
            "icon": "🛠",
            "home_url": self.home_url,
            "system_only": True,
            "operations": [{"module": "运营审计", "code": AUDIT_OP, "name": "查看运营审计"}],
            "data_types": [
                {
                    "code": m.code,
                    "name": m.name,
                    "description": "授「全部」级别：只读能看，读写能改，Owner 还能做不可恢复的操作",
                }
                for m in self.catalog.all()
            ],
            "roles": [
                {
                    "code": "OPS_AUDITOR",
                    "name": "运营审计员",
                    "description": "看全部模块的运营审计，什么都改不了",
                    "operations": [AUDIT_OP],
                }
            ],
        }

    async def run(self) -> None:
        uc = OpsGateway(self.client).user_center(stamp_of(None, Who.system().name))
        app = await uc.upsert_app(APP_CODE, self.spec())
        # 逐个：只有系统租户会往下走，全平台就一个
        for t in await uc.tenants():
            if not t.get("is_system"):
                continue
            apps = await uc.tenant_apps(t["id"])
            if any(a["app"]["id"] == app["id"] and a["enabled"] for a in apps):
                continue
            await uc.enable_app(t["id"], app["id"], True)
            logger.info("已给系统租户 %s 开通运营中心", t["code"])

    async def execute(self, ctx: JobContext, params: NoParams) -> None:
        try:
            await self.run()
        except CallFailed as exc:  # 用户中心还没起来、拒绝了：下一轮再来
            logger.warning("同步运营中心的应用目录失败：%s", exc.message)
