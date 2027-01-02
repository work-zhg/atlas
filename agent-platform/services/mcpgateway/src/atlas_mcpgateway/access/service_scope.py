from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from typing import Any
from uuid import UUID

from ..audit import AuditLog
from ..catalog.repository import ServiceRepository
from ..db.models import AnyService, ApiKey, McpService
from ..errors import Forbidden, Invalid
from ..i18n import t
from ..keys.owner import AGENT
from ..keys.service import ApiKeys
from .authorization import Access, Authorization, Operator

__all__ = ["Member", "MemberKind", "ServiceScope", "ServiceScopes"]


class MemberKind(StrEnum):
    """谁：agent 是智能体，id 是智能体编号；person 是成员，id 是用户中心的用户编号。"""

    AGENT = "agent"
    PERSON = "person"


@dataclass(frozen=True)
class Member:
    kind: MemberKind
    id: str
    name: str = ""
    tools: tuple[str, ...] | None = None
    holder: UUID | None = None

    @property
    def who(self) -> tuple[MemberKind, str]:
        return self.kind, self.id


@dataclass(frozen=True)
class ServiceScope:
    everyone: bool = False
    members: tuple[Member, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.everyone and not self.members

    def of(self, kind: MemberKind) -> list[Member]:
        return [m for m in self.members if m.kind is kind]

    def having(self, members: Collection[Member]) -> ServiceScope:
        held = {m.who: m for m in self.members} | {m.who: m for m in members}
        return replace(self, members=tuple(held.values()))

    def without(self, kind: MemberKind, member: str) -> ServiceScope:
        return replace(self, members=tuple(m for m in self.members if m.who != (kind, member)))

    def saved(self) -> dict[str, Any]:
        members = [
            {**asdict(m), "holder": str(m.holder) if m.holder else None} for m in self.members
        ]
        return {"everyone": self.everyone, "members": members}

    @classmethod
    def load(cls, saved: Mapping[str, Any] | None) -> ServiceScope:
        if not saved:
            return cls()
        return cls(saved["everyone"], tuple(_loaded(m) for m in saved["members"]))


def _loaded(saved: Mapping[str, Any]) -> Member:
    tools, holder = saved["tools"], saved["holder"]
    return Member(
        kind=MemberKind(saved["kind"]),
        id=saved["id"],
        name=saved["name"],
        tools=None if tools is None else tuple(tools),
        holder=UUID(holder) if holder else None,
    )


class ServiceScopes:
    def __init__(self, authz: Authorization, keys: ApiKeys, services: ServiceRepository) -> None:
        self._authz = authz
        self._keys = keys
        self._services = services

    async def require_editor(self, operator: Operator, svc: AnyService) -> None:
        if svc.platform:
            raise Forbidden(t("service.platformOnly", name=svc.name))
        if svc.drafting:
            if not operator.can_manage:
                raise Forbidden(t("access.manageRequired"))
            return
        await self._authz.require_assign(operator, svc.name)

    async def read(self, svc: AnyService) -> ServiceScope:
        return (await self.every([svc], await self._authz.on([svc])))[svc.name]

    async def every(
        self, services: Sequence[AnyService], granted: Mapping[str, Access]
    ) -> dict[str, ServiceScope]:
        keys = await self._keys.by_ids({k.key for access in granted.values() for k in access.keys})
        out: dict[str, ServiceScope] = {}
        for svc in services:
            if isinstance(svc, McpService) and svc.drafting:
                out[svc.name] = ServiceScope.load(svc.draft_scope)
                continue
            held = granted[svc.name].keys if svc.name in granted else []
            members = [_member(keys[k.key], k.tools) for k in held if k.key in keys]
            members.sort(key=lambda m: (m.kind, m.name, m.id))
            out[svc.name] = ServiceScope(svc.visibility == "public", tuple(members))
        return out

    async def set_everyone(self, svc: AnyService, everyone: bool, *, operator: Operator) -> None:
        await self.require_editor(operator, svc)
        if isinstance(svc, McpService) and svc.drafting:
            scope = ServiceScope.load(svc.draft_scope)
            svc.draft_scope = replace(scope, everyone=everyone).saved()
            return
        svc.visibility = "public" if everyone else "private"
        AuditLog.record(
            self._keys.session,
            actor=operator.uid,
            action="scope.everyone",
            target=svc.name,
            everyone=everyone,
        )

    async def put(self, svc: AnyService, members: Sequence[Member], *, operator: Operator) -> None:
        await self.require_editor(operator, svc)
        members = await self._checked(svc, members)
        if isinstance(svc, McpService) and svc.drafting:
            members = await self._named(members)
            svc.draft_scope = ServiceScope.load(svc.draft_scope).having(members).saved()
            return
        await self._grant(svc, members, operator.uid, may_create=operator.can_manage)

    async def remove(
        self, svc: AnyService, kind: MemberKind, member: str, *, operator: Operator
    ) -> None:
        await self.require_editor(operator, svc)
        if isinstance(svc, McpService) and svc.drafting:
            svc.draft_scope = ServiceScope.load(svc.draft_scope).without(kind, member).saved()
            return
        key = await self._key_of(kind, member)
        if key is not None:
            await self._authz.remove_members(svc, [key.uuid], operator=operator.uid)

    async def adopt(self, svc: McpService, scope: ServiceScope, *, operator: str) -> None:
        svc.visibility = "public" if scope.everyone else "private"
        svc.draft_scope = None
        await self._grant(svc, scope.members, operator, may_create=True)

    async def _grant(
        self, svc: AnyService, members: Sequence[Member], operator: str, *, may_create: bool
    ) -> None:
        if not members:
            return
        agents = {m.id: (m.name, m.holder) for m in members if m.kind is MemberKind.AGENT}
        people = [UUID(m.id) for m in members if m.kind is MemberKind.PERSON]
        by_agent = await self._keys.of_agents(agents, actor=operator, may_create=may_create)
        by_person = await self._keys.reserve(people, actor=operator)
        keys = {
            m.who: by_agent[m.id] if m.kind is MemberKind.AGENT else by_person[UUID(m.id)]
            for m in members
        }
        await self._authz.set_members(
            svc, {keys[m.who].uuid: m.tools for m in members}, operator=operator
        )

    async def _key_of(self, kind: MemberKind, member: str) -> ApiKey | None:
        if kind is MemberKind.AGENT:
            return await self._keys.client_key(AGENT, member)
        return await self._keys.user_key(_uid(member))

    async def _checked(self, svc: AnyService, members: Sequence[Member]) -> list[Member]:
        rows = await self._services.tools(svc, include_removed=True)
        known = {tool.name for tool in rows}
        out: dict[tuple[MemberKind, str], Member] = {}
        for m in members:
            member = replace(m, id=m.id.strip())
            if member.kind is MemberKind.PERSON:
                member = replace(member, id=str(_uid(member.id)))
            if member.tools is not None:
                chosen = tuple(dict.fromkeys(member.tools))
                unknown = [name for name in chosen if name not in known]
                if unknown:
                    raise Invalid(t("tool.missingFrom", service=svc.name, unknown=unknown))
                if not chosen:
                    raise Invalid(t("member.chooseTool"))
                member = replace(member, tools=chosen)
            out[member.who] = member
        return list(out.values())

    async def _named(self, members: Sequence[Member]) -> list[Member]:
        people = await self._authz.people([m.id for m in members if m.kind is MemberKind.PERSON])
        out = []
        for m in members:
            if m.kind is MemberKind.PERSON:
                if m.id not in people:
                    raise Invalid(t("member.missing"))
                m = replace(m, name=people[m.id]["name"])
            out.append(m)
        return out


def _uid(raw: str) -> UUID:
    try:
        return UUID(raw)
    except ValueError as exc:
        raise Invalid(t("member.missing")) from exc


def _member(key: ApiKey, tools: tuple[str, ...] | None) -> Member:
    if key.key_type == "user":
        return Member(MemberKind.PERSON, str(key.user_uuid), key.name, tools)
    return Member(MemberKind.AGENT, str(key.client_code), key.name, tools, key.holder)
