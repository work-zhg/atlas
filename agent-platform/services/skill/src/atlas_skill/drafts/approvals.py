from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import cast
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..check.items import CheckItem, Kind, Subject
from ..check.report import Grant, Placed, Unfinished
from ..db.models import SkillApproval

__all__ = ["Approvals"]


class Approvals:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def of(self, skills: Collection[UUID]) -> dict[UUID, set[Grant]]:
        out: dict[UUID, set[Grant]] = {uuid: set() for uuid in skills}
        if not out:
            return out
        rows = await self._s.scalars(
            select(SkillApproval).where(SkillApproval.skill_uuid.in_(list(out)))
        )
        for r in rows:
            subject = Subject(cast(Kind, r.kind), r.fingerprint)
            out[r.skill_uuid].add(Grant(CheckItem(r.item), subject, r.unchecked))
        return out

    async def grant(
        self, skill: UUID, still_open: Iterable[Placed | Unfinished], *, by: str, reason: str
    ) -> None:
        wanted = {one.grant: one.target.path for one in still_open}
        if not wanted:
            return
        await self._s.execute(
            insert(SkillApproval)
            .values(
                [
                    {
                        "tenant_uuid": TenantScope.require(),
                        "skill_uuid": skill,
                        "item": grant.item.value,
                        "kind": grant.subject.kind,
                        "fingerprint": grant.subject.fingerprint,
                        "unchecked": grant.unchecked,
                        "path": path,
                        "reason": reason,
                        "approved_by": by,
                    }
                    for grant, path in wanted.items()
                ]
            )
            .on_conflict_do_nothing(
                index_elements=["skill_uuid", "item", "kind", "fingerprint", "unchecked"]
            )
        )

    async def forget(self, skill: UUID) -> None:
        await self._s.execute(delete(SkillApproval).where(SkillApproval.skill_uuid == skill))
