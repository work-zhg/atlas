from __future__ import annotations

from dataclasses import dataclass

from ..access import Level
from ..accounts import AccountRepository
from ..instances import FileHost, Instance, ProjectRef
from .levels import level_of

__all__ = ["RepoMember", "members_of"]


@dataclass(frozen=True)
class RepoMember:
    uid: str | None
    username: str
    level: Level
    role: str
    inherited: bool = False


async def members_of(
    accounts: AccountRepository,
    instance: Instance,
    host: FileHost,
    ref: ProjectRef,
    *,
    inherited: bool,
) -> list[RepoMember]:
    found = await host.members(ref, effective=False)
    direct = {m.user_id: m.role for m in found}
    if inherited:
        found = await host.members(ref, effective=True)
    known = await accounts.by_remotes(instance.instance_uuid, [m.user_id for m in found])
    return [
        RepoMember(
            uid=known[m.user_id].subject_uid if m.user_id in known else None,
            username=m.username,
            level=level_of(instance.host_kind, m.role),
            role=m.role,
            inherited=direct.get(m.user_id) != m.role,
        )
        for m in found
    ]
