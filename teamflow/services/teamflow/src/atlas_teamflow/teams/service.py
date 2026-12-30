from __future__ import annotations

from collections.abc import Collection
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_notices import Notices
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import record
from ..db.base import ArchiveStatus
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..notices import TEAM_CHANGED
from ..outbound import acting_as
from .agents import AgentCard, AgentDirectory
from .members import GrantOut, PersonOut, TeamMember, TeamMembers
from .models import DigitalEmployee, Team
from .repository import TeamRepository

__all__ = ["TeamService"]


def _text(value: str | None, label: str, max_len: int, *, required: bool = True) -> str | None:
    v = (value or "").strip()
    if not v:
        if required:
            raise Invalid("VALIDATION_FAILED", t("input.required", label=label))
        return None
    if len(v) > max_len:
        raise Invalid("VALIDATION_FAILED", t("input.tooLong", label=label, count=max_len))
    return v


class TeamService:
    def __init__(
        self,
        session: AsyncSession,
        members: TeamMembers,
        agents: AgentDirectory,
        notices: Notices,
    ) -> None:
        self.session = session
        self.repo = TeamRepository(session)
        self.notices = notices
        self.members_acl = members
        self.directory = agents

    async def get(self, team_uuid: UUID) -> Team:
        team = await self.repo.get(team_uuid)
        if team is None:
            raise NotFound("TEAM_NOT_FOUND", t("team.missing"))
        return team

    async def get_many(self, team_uuids: Collection[UUID]) -> dict[UUID, Team]:
        return await self.repo.get_many(team_uuids)

    async def named(self, name: str) -> Team | None:
        return await self.repo.named(name.strip())

    async def owners(self, team_uuids: Collection[UUID]) -> dict[UUID, list[PersonOut]]:
        return await self.members_acl.owners(team_uuids)

    async def page(
        self,
        only: set[UUID] | None,
        *,
        q: str | None = None,
        include_archived: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Team], int]:
        if only is not None and not only:
            return [], 0
        return await self.repo.page(
            only=only, include_archived=include_archived, q=q, limit=limit, offset=offset
        )

    async def _check_name(self, name: str, exclude: UUID | None = None) -> None:
        if await self.repo.by_name(name, exclude=exclude):
            raise Conflict("NAME_CONFLICT", t("team.nameTaken"))

    async def create(
        self, name: str, description: str | None, members: list[dict[str, Any]], *, actor: UUID
    ) -> Team:
        clean = _text(name, t("input.teamName"), 64)
        assert clean is not None
        await self._check_name(clean)
        team = Team(
            name=clean,
            description=_text(description, t("input.description"), 500, required=False),
            created_by=actor,
            updated_by=actor,
        )
        self.repo.add(team)
        await self.session.flush()
        await self.members_acl.first_grant(team.uuid, team.name, actor, members)
        record(
            self.session, actor, "team.create", "team", team.uuid, team.name, members=len(members)
        )
        return team

    async def update(
        self,
        team_uuid: UUID,
        *,
        name: str | None,
        description: str | None,
        version: int | None,
        actor: UUID,
    ) -> Team:
        team = await self.get(team_uuid)
        if version is not None and version != team.version:
            raise Conflict("STALE_ROW_VERSION", t("team.changed"))
        if name is not None:
            clean = _text(name, t("input.teamName"), 64)
            assert clean is not None
            if clean != team.name:
                await self._check_name(clean, exclude=team.uuid)
                team.name = clean
                await self.members_acl.rename(team.uuid, clean)
        if description is not None:
            team.description = _text(description, t("input.description"), 500, required=False)
        team.version += 1
        team.updated_by = actor
        record(self.session, actor, "team.update", "team", team.uuid, team.name)
        await self.session.flush()
        return team

    async def archive(self, team_uuid: UUID, archived: bool, *, actor: UUID) -> Team:
        team = await self.get(team_uuid)
        status: ArchiveStatus = "archived" if archived else "active"
        if team.status != status:
            team.status = status
            team.version += 1
            team.updated_by = actor
            record(
                self.session,
                actor,
                f"team.{'archive' if archived else 'unarchive'}",
                "team",
                team.uuid,
                team.name,
            )
            await self.session.flush()
        return team

    async def accepting(self, team_uuid: UUID) -> bool:
        return (await self.get(team_uuid)).status == "active"

    async def members(self, team_uuid: UUID, min_level: str = "READ") -> list[TeamMember]:
        await self.get(team_uuid)
        return await self.members_acl.holders(team_uuid, min_level)

    async def grants(self, team_uuid: UUID) -> list[GrantOut]:
        await self.get(team_uuid)
        return await self.members_acl.grants(team_uuid)

    async def add_members(
        self, team_uuid: UUID, subjects: list[dict[str, Any]], level: str, *, actor: UUID
    ) -> None:
        team = await self.get(team_uuid)
        if not subjects:
            raise Invalid("VALIDATION_FAILED", t("member.choose"))
        await self.members_acl.grant(team.uuid, team.name, subjects, level, operator=actor)
        await self.notices.send(TEAM_CHANGED, team.uuid)
        record(
            self.session,
            actor,
            "team.member_add",
            "team",
            team.uuid,
            team.name,
            count=len(subjects),
            level=level,
        )

    async def set_member(self, team_uuid: UUID, acl_id: str, level: str, *, actor: UUID) -> None:
        team = await self.get(team_uuid)
        await self.members_acl.set_level(team.uuid, acl_id, level, operator=actor)
        await self.notices.send(TEAM_CHANGED, team.uuid)
        record(self.session, actor, "team.member_level", "team", team.uuid, team.name, level=level)

    async def remove_member(self, team_uuid: UUID, acl_id: str, *, actor: UUID) -> None:
        team = await self.get(team_uuid)
        row = await self.members_acl.revoke(team.uuid, acl_id, operator=actor)
        await self.notices.send(TEAM_CHANGED, team.uuid)
        record(
            self.session,
            actor,
            "team.member_remove",
            "team",
            team.uuid,
            team.name,
            subject=row["subject"]["name"],
        )

    async def agents(self, team_uuid: UUID) -> list[DigitalEmployee]:
        await self.get(team_uuid)
        return await self.repo.agents(team_uuid)

    async def agent(self, team_uuid: UUID, agent_uuid: UUID) -> DigitalEmployee:
        ta = next(iter(await self.repo.agents(team_uuid, [agent_uuid])), None)
        if ta is None:
            raise NotFound("AGENT_NOT_FOUND", t("team.noAgent"))
        return ta

    async def candidates(self, team_uuid: UUID, q: str | None) -> list[tuple[AgentCard, bool]]:
        await self.get(team_uuid)
        added = {ta.atlas_agent_id for ta in await self.repo.agents(team_uuid)}
        return [(c, c.atlas_agent_id in added) for c in await self.directory.list(q)]

    async def add_agent(
        self, team_uuid: UUID, atlas_agent_id: str, *, actor: UUID
    ) -> DigitalEmployee:
        team = await self.get(team_uuid)
        card = await self.directory.detail(atlas_agent_id)
        if card is None or card.status != "enabled":
            raise Invalid("AGENT_UNAVAILABLE", t("team.agentMissing"))
        if not card.is_digital_employee:
            raise Invalid("NOT_DIGITAL_EMPLOYEE", t("team.agentKind"))
        if card.my_level != "OWNER":
            raise Invalid(
                "AGENT_OWNER_REQUIRED",
                t("team.agentOwnerOnly"),
            )
        if await self.repo.agent_by_atlas_id(team.uuid, card.atlas_agent_id):
            raise Conflict("AGENT_EXISTS", t("team.agentAdded"))
        ta = DigitalEmployee(
            team_uuid=team.uuid,
            atlas_agent_id=card.atlas_agent_id,
            agent_uid=card.uid,
            name=card.name[:100],
            kind=card.kind,
            model=card.model,
            description=card.description,
            added_by=actor,
        )
        self.repo.add(ta)
        record(self.session, actor, "team.agent_add", "team", team.uuid, team.name, agent=ta.name)
        await self.session.flush()
        return ta

    async def remove_agent(self, team_uuid: UUID, agent_uuid: UUID, *, actor: UUID) -> None:
        team = await self.get(team_uuid)
        ta = await self.agent(team.uuid, agent_uuid)
        await self.repo.remove_agent(ta)
        record(
            self.session, actor, "team.agent_remove", "team", team.uuid, team.name, agent=ta.name
        )
        await self.session.flush()

    async def agent_cards(self, team_uuid: UUID) -> list[tuple[DigitalEmployee, AgentCard | None]]:
        rows = await self.agents(team_uuid)
        cards = await self.directory.details([ta.atlas_agent_id for ta in rows])
        return [(ta, cards.get(ta.atlas_agent_id)) for ta in rows]

    async def sync_agents(self, team_uuid: UUID) -> list[DigitalEmployee]:
        rows = await self.agent_cards(team_uuid)
        for ta, card in rows:
            if card:
                card.write_to(ta)
            else:
                ta.available = False
            ta.synced_at = utcnow()
        await self.session.flush()
        return [ta for ta, _ in rows]

    async def agent_uid(self, team_uuid: UUID, atlas_agent_id: str) -> UUID | None:
        ta = await self.repo.agent_by_atlas_id(team_uuid, atlas_agent_id)
        if ta is None:
            return None
        if ta.agent_uid is None:
            with acting_as(ta.added_by):
                card = await self.directory.detail(atlas_agent_id)
            ta.agent_uid = card.uid if card else None
        return ta.agent_uid

    async def grant_use(self, team_uuid: UUID, agent_uuids: list[UUID], uids: list[UUID]) -> None:
        if not agent_uuids or not uids:
            return
        by_owner: dict[UUID, list[str]] = {}
        for ta in await self.repo.agents(team_uuid, agent_uuids):
            by_owner.setdefault(ta.added_by, []).append(ta.atlas_agent_id)
        # 逐个：身份在请求头里，一个接入人一次；一个团队的接入人就几个管理员
        for owner, atlas_agent_ids in by_owner.items():
            await self.directory.share_use(atlas_agent_ids, uids, operator=owner)
