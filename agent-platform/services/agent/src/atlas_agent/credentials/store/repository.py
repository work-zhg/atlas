"""CredentialRepository：读写 credential、credential_slot、credential_owner_setting、
credential_event。

★ 改动先锁行（get(lock=True)）：停用、换新、修改可能同时被点，锁住再改；version 只在换原文时加。
★ 同一主体一个槽只有一条由唯一约束兜底：并发新建时后到的在 flush 时失败（服务翻成 SlotTaken）。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...db.models import Credential, CredentialEvent, CredentialOwnerSetting, CredentialSlot
from .values import CredentialOwner

__all__ = ["CredentialRepository"]


def _of(owner: CredentialOwner) -> list:
    return [Credential.owner_kind == owner.kind.value, Credential.owner_uuid == owner.uuid]


class CredentialRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, credential_uuid: UUID, *, lock: bool = False) -> Credential | None:
        stmt = select(Credential).where(Credential.credential_uuid == credential_uuid)
        if lock:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def of_owner(self, owner: CredentialOwner) -> list[Credential]:
        stmt = select(Credential).where(*_of(owner)).order_by(Credential.created_at, Credential.id)
        return list((await self._session.scalars(stmt)).all())

    async def count_of(self, owners: Sequence[CredentialOwner]) -> dict[CredentialOwner, int]:
        out: dict[CredentialOwner, int] = {o: 0 for o in owners}
        for row in await self._of_owners(owners, enabled_only=False):
            for o in owners:
                if o.kind.value == row.owner_kind and o.uuid == row.owner_uuid:
                    out[o] += 1
        return out

    async def enabled_of(self, owners: Sequence[CredentialOwner]) -> list[Credential]:
        return await self._of_owners(owners, enabled_only=True)

    async def _of_owners(
        self, owners: Sequence[CredentialOwner], *, enabled_only: bool
    ) -> list[Credential]:
        if not owners:
            return []
        stmt = select(Credential).where(or_(*(and_(*_of(o)) for o in owners)))
        if enabled_only:
            stmt = stmt.where(Credential.enabled.is_(True))
        stmt = stmt.order_by(Credential.created_at, Credential.id)
        return list((await self._session.scalars(stmt)).all())

    async def slots_of(self, credential_uuids: Iterable[UUID]) -> dict[UUID, list[str]]:
        wanted = list(credential_uuids)
        out: dict[UUID, list[str]] = {u: [] for u in wanted}
        if not wanted:
            return out
        rows = await self._session.execute(
            select(CredentialSlot.credential_uuid, CredentialSlot.slot)
            .where(CredentialSlot.credential_uuid.in_(wanted))
            .order_by(CredentialSlot.id)
        )
        for credential_uuid, slot in rows.tuples():
            out[credential_uuid].append(slot)
        return out

    async def holders(self, owner: CredentialOwner, slots: Iterable[str]) -> dict[str, UUID]:
        """这个主体里，这几个槽现在被哪条凭据占着。"""
        wanted = list(slots)
        if not wanted:
            return {}
        rows = await self._session.execute(
            select(CredentialSlot.slot, CredentialSlot.credential_uuid).where(
                CredentialSlot.owner_kind == owner.kind.value,
                CredentialSlot.owner_uuid == owner.uuid,
                CredentialSlot.slot.in_(wanted),
            )
        )
        return {slot: credential_uuid for slot, credential_uuid in rows}

    async def replace_slots(self, row: Credential, slots: Iterable[str]) -> None:
        await self._session.execute(
            delete(CredentialSlot).where(CredentialSlot.credential_uuid == row.credential_uuid)
        )
        for slot in dict.fromkeys(slots):
            self._session.add(
                CredentialSlot(
                    credential_uuid=row.credential_uuid,
                    owner_kind=row.owner_kind,
                    owner_uuid=row.owner_uuid,
                    slot=slot,
                )
            )

    async def setting(
        self, owner: CredentialOwner, *, lock: bool = False
    ) -> CredentialOwnerSetting | None:
        stmt = select(CredentialOwnerSetting).where(
            CredentialOwnerSetting.owner_kind == owner.kind.value,
            CredentialOwnerSetting.owner_uuid == owner.uuid,
        )
        if lock:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def use_shared(self, owner: CredentialOwner) -> bool:
        """没有设置 = 用共享凭据。"""
        row = await self.setting(owner)
        return True if row is None else row.use_shared

    def add(self, row: Credential | CredentialOwnerSetting) -> None:
        self._session.add(row)

    async def remove(self, row: Credential) -> None:
        await self._session.execute(
            delete(CredentialSlot).where(CredentialSlot.credential_uuid == row.credential_uuid)
        )
        await self._session.execute(
            delete(Credential).where(Credential.credential_uuid == row.credential_uuid)
        )

    async def remove_setting(self, owner: CredentialOwner) -> None:
        await self._session.execute(
            delete(CredentialOwnerSetting).where(
                CredentialOwnerSetting.owner_kind == owner.kind.value,
                CredentialOwnerSetting.owner_uuid == owner.uuid,
            )
        )

    def record(self, event: CredentialEvent) -> None:
        self._session.add(event)

    async def flush(self) -> None:
        await self._session.flush()
