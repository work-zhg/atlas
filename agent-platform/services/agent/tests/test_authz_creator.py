from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_agent.auth.agent_access import AgentAccess, edit_level
from atlas_agent.auth.principal import Principal
from atlas_agent.db.models import Agent
from atlas_agent.errors import Forbidden, NotFound

ME = uuid4()
OTHER = uuid4()


def _agent(status: str = "enabled", *, subject: str = "user") -> Agent:
    return Agent(agent_uuid=uuid4(), status=status, created_by_uuid=ME, auth_subject=subject)


class _UC:
    def __init__(self, levels: dict[tuple[UUID, str], str]) -> None:
        self.levels = levels

    async def data_checks(self, code: str, data_ids: list[str], user_id: UUID) -> dict[str, str]:
        assert code == "AtlasAgent"
        return {d: self.levels.get((user_id, d), "NONE") for d in data_ids}

    async def data_accessible(self, code: str, user_id: UUID, **_: Any) -> Any:
        return {d: lv for (u, d), lv in self.levels.items() if u == user_id}, "NONE"


async def test_levels_follow_status() -> None:
    mine, draft, archived = _agent(), _agent("draft"), _agent("archived")
    uc = _UC(
        {
            (ME, str(mine.agent_uuid)): "READ",
            (ME, str(draft.agent_uuid)): "READ",
            (ME, str(archived.agent_uuid)): "WRITE",
        }
    )
    access = AgentAccess(uc)  # type: ignore[arg-type]
    me = Principal(uid=ME)
    assert await access.require(me, mine) == "READ"
    with pytest.raises(NotFound):
        await access.require(me, draft)
    with pytest.raises(NotFound):
        await access.require(me, archived)
    with pytest.raises(Forbidden):
        await access.require(me, mine, edit_level(mine))
    with pytest.raises(NotFound):
        await access.require(Principal(uid=OTHER), mine)
    with pytest.raises(Forbidden):
        await access.require_use(Principal(uid=OTHER), mine)


async def test_editing_agent_subject_needs_owner() -> None:
    as_user, as_agent = _agent(), _agent(subject="agent")
    assert edit_level(as_user) == "WRITE" and edit_level(as_agent) == "OWNER"
    uc = _UC({(ME, str(as_user.agent_uuid)): "WRITE", (ME, str(as_agent.agent_uuid)): "WRITE"})
    access = AgentAccess(uc)  # type: ignore[arg-type]
    me = Principal(uid=ME)
    assert await access.require(me, as_user, edit_level(as_user)) == "WRITE"
    with pytest.raises(Forbidden):
        await access.require(me, as_agent, edit_level(as_agent))


async def test_managing_all_agents_is_a_data_permission_not_a_role() -> None:
    theirs = _agent()
    access = AgentAccess(_UC({}))  # type: ignore[arg-type]

    by_role = Principal(uid=OTHER, operations=frozenset({"agent:manage_all"}))
    with pytest.raises(NotFound):
        await access.require(by_role, theirs, "WRITE")

    writer = Principal(uid=OTHER, data_levels={"AtlasAgent": "WRITE"})
    assert await access.require(writer, theirs, "WRITE") == "WRITE"
    with pytest.raises(Forbidden):
        await access.require(writer, theirs, "OWNER")

    owner = Principal(uid=OTHER, data_levels={"AtlasAgent": "OWNER"})
    assert await access.require(owner, theirs, "OWNER") == "OWNER"


async def test_visibility_condition() -> None:
    a = _agent()
    access = AgentAccess(_UC({(ME, str(a.agent_uuid)): "READ"}))  # type: ignore[arg-type]
    vis = await access.visibility(Principal(uid=ME))
    assert vis.levels == {a.agent_uuid: "READ"} and not vis.all_
    sql = str(vis.condition().compile(compile_kwargs={"literal_binds": True}))
    assert str(a.agent_uuid).replace("-", "") in sql.replace("-", "")
    nothing = await AgentAccess(_UC({})).visibility(Principal(uid=OTHER))  # type: ignore[arg-type]
    assert str(nothing.condition()) == "false"
    owner = await access.visibility(Principal(uid=ME, data_levels={"AtlasAgent": "OWNER"}))
    assert owner.all_


async def test_without_user_center_nothing_is_restricted() -> None:
    access = AgentAccess(None)
    assert await access.require(Principal(uid=OTHER), _agent("archived"), "OWNER") == "OWNER"
    assert (await access.visibility(Principal(uid=OTHER))).all_


def test_auth_uid_defaults_to_uid_and_apps_are_not_humans() -> None:
    p = Principal(uid=ME)
    assert p.auth_uid == ME and p.app is None
    assert Principal(uid=ME, caller_app="gateway").app is None
    assert Principal(uid=ME, caller_app="teamflow").app == "teamflow"
    assert Principal(uid=ME, auth_uid=OTHER).auth_uid == OTHER
