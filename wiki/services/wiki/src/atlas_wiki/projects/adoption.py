from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, Caller, Level, Visibility
from ..errors import Conflict, Invalid
from ..i18n import t
from ..repo import RepoChoice, RepoHost, RepoMember, RepoPlan, RepoRef
from .model import Adopting
from .repository import ProjectRepository

__all__ = ["Adoption", "AdoptionPreview", "Choice", "Choices", "Newcomer"]


@dataclass(frozen=True)
class Choice:
    repo: RepoChoice
    used_by: str | None


@dataclass(frozen=True)
class Choices:
    items: list[Choice]
    more: bool
    notices: list[str]


@dataclass(frozen=True)
class Newcomer:
    uid: str
    name: str
    digital: bool
    level: Level
    inherited: bool


@dataclass(frozen=True)
class AdoptionPreview:
    plan: RepoPlan
    members: list[Newcomer]
    unlinked: list[RepoMember]


class Adoption:
    def __init__(self, session: AsyncSession, access: AccessControl, host: RepoHost) -> None:
        self.rows = ProjectRepository(session)
        self._access = access
        self._host = host

    async def choices(self, caller: Caller, q: str, page: int) -> Choices:
        self._access.require_create(caller)
        found = await self._host.choices(caller.auth_uid, q, page)
        used = await self.rows.many([c.used_by for c in found.items if c.used_by is not None])
        seen = await self._access.visible(caller)
        names = {
            uuid: p.name
            for uuid, p in used.items()
            if (p.ready and seen.sees(p)) or p.created_by == UUID(caller.auth_uid)
        }
        return Choices(
            [Choice(c, names.get(c.used_by) if c.used_by else None) for c in found.items],
            found.more,
            list(found.notices),
        )

    async def preview(self, caller: Caller, ref: RepoRef) -> AdoptionPreview:
        self._access.require_create(caller)
        plan = await self._host.plan(caller.auth_uid, ref)
        linked = {str(m.uid): m for m in plan.members if m.uid is not None}
        people = await self._access.uc.users(list(linked))
        return AdoptionPreview(
            plan,
            [
                Newcomer(
                    uid,
                    people[uid]["name"],
                    people[uid]["user_type"] == "digital",
                    m.level,
                    m.inherited,
                )
                for uid, m in linked.items()
                if uid in people and people[uid]["status"] == "active"
            ],
            [m for m in plan.members if m.uid is None],
        )

    async def prepare(self, caller: Caller, ref: RepoRef, visibility: Visibility) -> Adopting:
        found = await self.preview(caller, ref)
        if found.plan.used:
            raise Conflict("REPO_USED", t("adopt.taken"))
        if found.plan.too_many_files:
            raise Invalid("PROJECT_TOO_LARGE", t("adopt.tooManyFiles"))
        if visibility is Visibility.PRIVATE:
            private_only(found.plan.open_to_all)
        levels = {m.uid: m.level.code for m in found.members if m.uid != caller.auth_uid}
        return {
            "instance_id": str(ref.instance_id),
            "remote_id": ref.remote_id,
            "members": {uid: code for uid, code in levels.items() if code != "NONE"},
        }


def private_only(open_to_all: bool) -> None:
    if open_to_all:
        raise Conflict(
            "REPO_VISIBLE_TO_ALL",
            t("adopt.visibleToAll"),
        )
