from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any, TypedDict
from uuid import UUID

from atlas_ucclient import Grant, GrantLevel, SubjectType

from ..errors import Invalid, NotFound
from ..i18n import t
from ..usercenter import TEAM_CODE, UserCenter

__all__ = ["LEVELS", "DeptOut", "GrantOut", "PersonOut", "TeamMember", "TeamMembers"]

LEVELS = ("OWNER", "WRITE", "READ")


@dataclass(frozen=True)
class TeamMember:
    uid: UUID
    name: str
    account: str
    level: GrantLevel


class GrantSubject(TypedDict):
    type: SubjectType
    id: str
    name: str


class GrantOut(TypedDict):
    """一条授权（可以是人或部门）：改级别、移除按它的 id。"""

    id: str
    subject: GrantSubject
    permission: GrantLevel
    include_sub: bool


class PersonOut(TypedDict):
    id: str
    name: str
    account: str


class DeptOut(TypedDict):
    id: str
    parent_id: str | None
    name: str


def _grant(level: str, subject: dict[str, Any]) -> Grant:
    if level not in LEVELS:
        raise Invalid("VALIDATION_FAILED", t("member.badLevel"))
    stype = str(subject.get("type", "USER")).upper()
    if stype not in ("USER", "DEPT"):
        raise Invalid("VALIDATION_FAILED", t("member.badKind"))
    include_sub = stype == "DEPT" and bool(subject.get("include_sub"))
    return Grant(level, stype, str(subject["id"]), include_sub)


class TeamMembers:
    def __init__(self, uc: UserCenter) -> None:
        self.uc = uc

    async def holders(self, team_uuid: UUID, min_level: str = "READ") -> list[TeamMember]:
        out = []
        for h in await self.uc.holders(TEAM_CODE, team_uuid, min_level):
            u = h["user"]
            out.append(TeamMember(UUID(u["id"]), u["name"], u["account"], h["permission"]))
        return out

    async def owners(self, team_uuids: Collection[UUID]) -> dict[UUID, list[PersonOut]]:
        if not team_uuids:
            return {}
        rosters = await self.uc.rosters(TEAM_CODE, list(team_uuids))
        uids = {
            team: [uid for uid, level in rosters.get(str(team), {}).items() if level == "OWNER"]
            for team in team_uuids
        }
        wanted = dict.fromkeys(UUID(uid) for of_team in uids.values() for uid in of_team)
        known = {u["id"]: u for u in await self.uc.users_by_id(list(wanted))} if wanted else {}
        return {
            team: [
                {"id": uid, "name": known[uid]["name"], "account": known[uid]["account"]}
                for uid in of_team
                if uid in known
            ]
            for team, of_team in uids.items()
        }

    async def grants(self, team_uuid: UUID) -> list[GrantOut]:
        return [
            {
                "id": g["id"],
                "subject": {
                    "type": g["subject"]["type"],
                    "id": g["subject"]["id"],
                    "name": g["subject"]["name"],
                },
                "permission": g["permission"],
                "include_sub": g["include_sub"],
            }
            for g in await self.uc.acl(TEAM_CODE, team_uuid)
        ]

    async def first_grant(
        self, team_uuid: UUID, name: str, owner: UUID, members: list[dict[str, Any]]
    ) -> None:
        grants = [_grant("OWNER", {"type": "USER", "id": owner})]
        for m in members:
            if str(m.get("type", "USER")).upper() == "USER" and str(m["id"]) == str(owner):
                continue
            grants.append(_grant(str(m.get("level") or "WRITE").upper(), m))
        await self.uc.write_grants(TEAM_CODE, team_uuid, name, grants, operator=None)

    async def grant(
        self,
        team_uuid: UUID,
        name: str,
        subjects: list[dict[str, Any]],
        level: str,
        *,
        operator: UUID,
    ) -> None:
        await self.uc.write_grants(
            TEAM_CODE, team_uuid, name, [_grant(level, s) for s in subjects], operator=operator
        )

    async def set_level(self, team_uuid: UUID, acl_id: str, level: str, *, operator: UUID) -> None:
        await self._grant_row(team_uuid, acl_id)
        _grant(level, {"type": "USER", "id": "x"})
        await self.uc.update_grant(acl_id, operator, permission=level)

    async def revoke(self, team_uuid: UUID, acl_id: str, *, operator: UUID) -> GrantOut:
        row = await self._grant_row(team_uuid, acl_id)
        await self.uc.delete_grant(acl_id, operator)
        return row

    async def rename(self, team_uuid: UUID, name: str) -> None:
        await self.uc.rename_data(TEAM_CODE, team_uuid, name)

    async def _grant_row(self, team_uuid: UUID, acl_id: str) -> GrantOut:
        for g in await self.grants(team_uuid):
            if g["id"] == acl_id:
                return g
        raise NotFound("GRANT_NOT_FOUND", t("member.missing"))

    async def people(self, q: str | None) -> list[PersonOut]:
        return [
            {"id": u["id"], "name": u["name"], "account": u["account"]}
            for u in await self.uc.search_users(q)
        ]

    async def depts(self) -> list[DeptOut]:
        return [
            {"id": d["id"], "parent_id": d["parent_id"], "name": d["name"]}
            for d in await self.uc.depts()
        ]
