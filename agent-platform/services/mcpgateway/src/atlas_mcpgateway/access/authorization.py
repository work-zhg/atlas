"""Authorization：授权的唯一入口（c4-model/mcpgateway/code-access.html）。

回答三件事：一个主体（Key）能用哪些服务和工具；一个人能不能管理网关、能给哪些服务授权；给主体
授权、增删所有者。还替 API Key 在用户中心登记、停用权限主体。授权本身都在用户中心。

    服务级   McpServer / 服务名        → 主体 READ：全部工具，含以后新增的
    工具级   McpTool / 服务名/工具名    → 主体 READ：只能用这个工具
    所有者   McpServer / 服务名        → 人 OWNER：能给 Key 分配这个服务的权限

★ 只认主体 uid，不认识 Key：授权列表给出「主体 → 范围」，由管理接口换成 Key。
★ 一个主体在一个服务上只有一种范围：服务级，或者若干个工具。改范围时先收回再授予（中途失败只会
  比目标少，不会多）；改成服务级的先授（它已经覆盖全部工具）。
★ 用户中心、数据库都一次问一批：一次改几个服务、几十个工具，也是固定的几次请求。
★ 用户中心要求改授权的人是这条数据的 Owner：McpTool 第一次工具级授权时才登记，Owner = 服务此刻
  的所有者；增删服务的所有者时同步到这个服务登记过的每个工具对象。MCP 管理员靠「全部 MCP 服务 /
  全部 MCP 工具 · 所有者」（数据编码级授权）。
★ 谁能授权由网关先判（MCP 管理员，或这个服务的所有者），用户中心再按操作人校验一遍。
★ 判权缓存只给调用链路（access_of）；管理页面显示的授权现查（accesses）。收回、新授后清掉本进程里
  这个主体的缓存；别的实例等缓存过期。
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from uuid import UUID

from atlas_ucclient import UserDetail, UserInfo
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import AuditLog
from ..catalog.repository import ServiceRepository
from ..db.models import AnyService
from ..errors import Conflict, Forbidden, Invalid, Unauthorized
from .key_access import AccessCache, KeyAccess
from .objects import DataObjectRegistry
from .usercenter import DATA_SERVER, DATA_TOOL, AclEntry, NewObject, UserCenter, tool_data_id

__all__ = [
    "MCP_MANAGE",
    "Authorization",
    "GrantScope",
    "Operator",
    "ScopeChange",
    "ServerGrants",
    "SubjectScope",
]

#: 登记、修改、停用服务；改连接、上游凭据和工具；管理全部 API Key。
#: 给 Key 分配某个服务的权限不靠操作码，靠该服务的「所有者」数据权限
MCP_MANAGE = "mcp:manage"


@dataclass(frozen=True)
class Operator:
    """管理端的操作人：X-Uid 谁在用，X-Auth-Uid 按谁判。"""

    uid: str
    auth_uid: str
    operations: frozenset[str] = frozenset()
    #: 是哪些服务的所有者（Authorization.with_ownership 之后才有）
    owned: frozenset[str] | None = None
    #: 有「全部 MCP 服务 · 所有者」
    owns_all: bool = False

    @property
    def can_manage(self) -> bool:
        return MCP_MANAGE in self.operations

    def can_assign(self, service: str) -> bool:
        """能不能给这个服务授权：MCP 管理员，或它的所有者。"""
        if self.can_manage:
            return True
        if self.owned is None:
            raise RuntimeError("先用 Authorization.with_ownership 取所有者信息")
        return self.owns_all or service in self.owned

    @property
    def grants_anything(self) -> bool:
        """MCP 管理员，或至少是一个服务的所有者。"""
        return self.can_manage or self.owns_all or bool(self.owned)


class GrantScope(StrEnum):
    """一个主体在一个服务上只有一种范围。公开服务不需要授权。"""

    ALL = "all"  # 服务级：全部工具，以后新增的也算
    TOOLS = "tools"  # 只有指定的几个工具
    NONE = "none"  # 没有（收回）

    @classmethod
    def parse(cls, value: str) -> GrantScope:
        try:
            return cls(value)
        except ValueError:
            raise Invalid("范围只能是 all（全部工具）、tools（指定工具）或 none（收回）") from None


@dataclass(frozen=True)
class SubjectScope:
    """一个主体在一个服务上的范围：all = 服务级；tools = 只有 tools 里这几个。"""

    subject: str
    scope: GrantScope
    tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScopeChange:
    """把一个主体在 service 上的范围改成 scope（all / tools / none）。"""

    service: AnyService
    scope: GrantScope
    tools: tuple[str, ...] = ()

    def checked(self, existing: Collection[str]) -> ScopeChange:
        """existing：服务现在有的工具。→ 去掉重复、多余的工具；不合规抛 Invalid。"""
        if self.service.visibility == "public" and self.scope is not GrantScope.NONE:
            raise Invalid("公开服务不需要授权：任何有效的 Key 都能用全部工具")
        if self.scope is not GrantScope.TOOLS:
            return replace(self, tools=())
        wanted = tuple(dict.fromkeys(self.tools))
        unknown = [n for n in wanted if n not in existing]
        if unknown:
            raise Invalid(f"MCP 服务 {self.service.name} 上没有工具：{'、'.join(unknown)}")
        if not wanted:
            raise Invalid("请至少选一个工具")
        return replace(self, tools=wanted)


@dataclass(frozen=True)
class ServerGrants:
    owners: list[AclEntry]
    subjects: list[SubjectScope]


class Authorization:
    def __init__(
        self,
        session: AsyncSession,
        uc: UserCenter,
        cache: AccessCache,
        services: ServiceRepository,
    ) -> None:
        self._s = session
        self._uc = uc
        self._cache = cache
        self._services = services
        self._objects = DataObjectRegistry(session)

    # ------------------------------------------------------------------ 判权

    async def access_of(self, subject: str) -> KeyAccess:
        """调用链路：这个主体能用什么（缓存）。用户中心不可用、缓存又过期时抛 Unavailable。"""
        return await self._cache.get(subject)

    async def accesses(self, subjects: Collection[str]) -> dict[str, KeyAccess]:
        """管理页面：这些主体各自能用什么（现查，一次请求）。"""
        found = await self._uc.key_access(subjects)
        return {s: found.get(s, KeyAccess()) for s in subjects}

    # ------------------------------------------------------------------ 管理端身份

    async def operator(self, uid: str, auth_uid: str, tenant: UUID) -> Operator:
        """授权快照里的操作码。不在这个租户里、账号停用 → 401。"""
        snap = await self._uc.authz(auth_uid, tenant)
        if snap.tenant is not None and snap.tenant != tenant:
            raise Unauthorized("请求头里的租户和用户所属的不一致")
        return Operator(uid=uid, auth_uid=auth_uid, operations=snap.operations)

    async def with_ownership(self, op: Operator) -> Operator:
        """补上这个人是哪些服务的所有者（每次都问用户中心，不缓存）。"""
        if op.owned is not None:
            return op
        owned, owns_all = await self._uc.owned(op.auth_uid)
        return replace(op, owned=owned, owns_all=owns_all)

    async def require_assign(self, op: Operator, *services: str) -> Operator:
        op = op if op.can_manage else await self.with_ownership(op)
        for service in services:
            if not op.can_assign(service):
                raise Forbidden(f"只有 MCP 服务 {service} 的所有者或 MCP 管理员可以授权")
        return op

    async def require_grantor(self, op: Operator) -> Operator:
        op = op if op.can_manage else await self.with_ownership(op)
        if not op.grants_anything:
            raise Forbidden("只有服务所有者或 MCP 管理员可以授权")
        return op

    # ------------------------------------------------------------------ 查询

    async def grants_of(self, svc: AnyService) -> ServerGrants:
        """一个服务的所有者，以及授给了哪些主体（服务级、工具级）。"""
        acl = (await self._uc.acl(DATA_SERVER, [svc.name]))[svc.name]
        scopes: dict[str, tuple[GrantScope, list[str]]] = {
            e.subject_id: (GrantScope.ALL, []) for e in acl if e.level == "READ"
        }
        tools = [o.data_id for o in await self._objects.tools_of([svc.uuid])]
        for data_id, rows in (await self._uc.acl(DATA_TOOL, tools)).items():
            tool = data_id.partition("/")[2]
            for e in rows:
                if e.level != "READ":
                    continue
                scope, names = scopes.setdefault(e.subject_id, (GrantScope.TOOLS, []))
                if scope is GrantScope.TOOLS:
                    names.append(tool)
        return ServerGrants(
            _owners(acl),
            [SubjectScope(s, scope, tuple(sorted(names))) for s, (scope, names) in scopes.items()],
        )

    # ------------------------------------------------------------------ 给主体授权

    async def set_scopes(
        self, subject: str, changes: Sequence[ScopeChange], *, operator: str
    ) -> None:
        """把这个主体在这些服务上的范围改成目标。"""
        # ★ 锁住这些服务：两个人同时第一次授权同一个工具时，后一个要看到前一个登记的数据对象
        await self._services.lock_many([c.service for c in changes])
        tools = await self._services.tools_of([c.service for c in changes])
        changes = [c.checked({t.name for t in tools[c.service.uuid]}) for c in changes]
        servers = await self._uc.acl(DATA_SERVER, [c.service.name for c in changes])
        registered = await self._uc.acl(
            DATA_TOOL,
            [o.data_id for o in await self._objects.tools_of([c.service.uuid for c in changes])],
        )

        def mine(rows: Collection[AclEntry]) -> list[AclEntry]:
            return [e for e in rows if e.subject_id == subject]

        to_servers: list[str] = []  # 要授服务级的服务
        to_tools: list[str] = []  # 要授工具级、已经登记过的工具
        new_tools: dict[str, tuple[ScopeChange, NewObject]] = {}  # 要授工具级、还没登记的工具
        revoked: list[str] = []
        for c in changes:
            name = c.service.name
            on_server = mine(servers[name])
            if c.scope is not GrantScope.ALL:
                revoked += [e.id for e in on_server]
            elif not on_server:
                to_servers.append(name)
            wanted = {tool_data_id(name, t): t for t in c.tools}
            for data_id, rows in registered.items():
                if data_id.partition("/")[0] == name and data_id not in wanted:
                    revoked += [e.id for e in mine(rows)]
            for data_id, tool in wanted.items():
                if data_id not in registered:
                    new_tools[data_id] = (
                        c,
                        NewObject(
                            data_id,
                            f"{c.service.display_name or name} · {tool}",
                            owners=tuple(e.subject_id for e in _owners(servers[name])),
                            readers=(subject,),
                        ),
                    )
                elif not mine(registered[data_id]):
                    to_tools.append(data_id)

        await self._uc.grant(DATA_SERVER, to_servers, operator, level="READ", users=[subject])
        await self._uc.revoke(revoked, operator)
        await self._uc.grant(DATA_TOOL, to_tools, operator, level="READ", users=[subject])
        if new_tools:
            await self._register_tools([o for _, o in new_tools.values()])
            await self._objects.add(
                DATA_TOOL, {i: c.service.uuid for i, (c, _) in new_tools.items()}
            )
        self._cache.forget(subject)
        for c in changes:
            AuditLog.record(
                self._s,
                actor=operator,
                action="grant.set",
                target=f"{c.service.name}:{subject}",
                scope=c.scope.value,
                tools=list(c.tools),
            )

    async def _register_tools(self, objects: Sequence[NewObject]) -> None:
        try:
            await self._uc.register(DATA_TOOL, objects)
        except Conflict:
            # 用户中心里有同名的、网关不知道的数据对象（工具删掉又加回来、旧版本留下的）：清掉重来
            await self._uc.drop(DATA_TOOL, [o.data_id for o in objects])
            await self._uc.register(DATA_TOOL, objects)

    # ------------------------------------------------------------------ 所有者

    async def add_owner(self, svc: AnyService, user: str, *, operator: str) -> None:
        info = await self._uc.user(user)
        if info is None or info.get("status") != "active":
            raise Invalid("用户中心里找不到这个用户，或已停用")
        if info.get("user_type") == "digital":
            raise Invalid("所有者必须是人")
        servers, tools = await self._acl_with_tools(svc)
        for data_code, acl in ((DATA_SERVER, servers), (DATA_TOOL, tools)):
            missing = [i for i, rows in acl.items() if not _owned_by(rows, user)]
            await self._uc.grant(data_code, missing, operator, level="OWNER", users=[user])
        AuditLog.record(self._s, actor=operator, action="owner.add", target=svc.name, user=user)

    async def remove_owner(self, svc: AnyService, user: str, *, operator: str) -> None:
        servers, tools = await self._acl_with_tools(svc)
        rows = [e for acl in (servers, tools) for r in acl.values() for e in _owned_by(r, user)]
        await self._uc.revoke([e.id for e in rows], operator)
        AuditLog.record(self._s, actor=operator, action="owner.remove", target=svc.name, user=user)

    async def _acl_with_tools(
        self, svc: AnyService
    ) -> tuple[dict[str, list[AclEntry]], dict[str, list[AclEntry]]]:
        """服务的 McpServer、它登记过的每个 McpTool 的授权。"""
        tools = [o.data_id for o in await self._objects.tools_of([svc.uuid])]
        return (
            await self._uc.acl(DATA_SERVER, [svc.name]),
            await self._uc.acl(DATA_TOOL, tools),
        )

    # ------------------------------------------------------------------ 权限主体（API Key 用）

    async def register_subject(self, *, ref: str, name: str, owner: str) -> str:
        """按 ref 幂等登记（数字员工）。→ 主体 uid。"""
        return await self._uc.create_subject(ref=ref, name=name, owner=owner)

    async def set_subject_active(self, uid: str, active: bool) -> None:
        """停用后用户中心对它一律回「无权限」。"""
        await self._uc.set_subject_active(uid, active)

    async def person(self, uid: str) -> UserDetail | None:
        return await self._uc.user(uid)

    async def search_people(self, q: str) -> list[UserInfo]:
        return await self._uc.search_users(q)


def _owners(rows: Collection[AclEntry]) -> list[AclEntry]:
    return [e for e in rows if e.level == "OWNER" and e.subject_type == "USER"]


def _owned_by(rows: Collection[AclEntry], user: str) -> list[AclEntry]:
    return [e for e in _owners(rows) if e.subject_id == user]
