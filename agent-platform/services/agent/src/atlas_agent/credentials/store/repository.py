"""CredentialRepository：读写 credential、credential_slot、credential_owner_setting、
credential_event。

★ 改动先锁行（get(lock=True)）：停用、换新、修改可能同时被点，锁住再改；version 只在换原文时加。
★ 同一主体一个槽只有一条由唯一约束兜底：并发新建时后到的在 flush 时失败（服务翻成 SlotTaken）。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select, tuple_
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
        if not owners:
            return {}
        rows = await self._session.execute(
            select(Credential.owner_kind, Credential.owner_uuid, func.count())
            .where(
                tuple_(Credential.owner_kind, Credential.owner_uuid).in_(
                    [(o.kind.value, o.uuid) for o in owners]
                )
            )
            .group_by(Credential.owner_kind, Credential.owner_uuid)
        )
        found = {(kind, uuid): n for kind, uuid, n in rows}
        return {o: found.get((o.kind.value, o.uuid), 0) for o in owners}

    async def enabled_of(self, owners: Sequence[CredentialOwner]) -> list[Credential]:
        if not owners:
            return []
        stmt = (
            select(Credential)
            .where(or_(*(and_(*_of(o)) for o in owners)), Credential.enabled.is_(True))
            .order_by(Credential.created_at, Credential.id)
        )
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

    async def any_holds(self, owners: Sequence[CredentialOwner], slot: str) -> bool:
        """这几个主体里有没有哪个有凭据占着这个槽。"""
        if not owners:
            return False
        stmt = select(CredentialSlot.id).where(
            CredentialSlot.slot == slot,
            tuple_(CredentialSlot.owner_kind, CredentialSlot.owner_uuid).in_(
                [(o.kind.value, o.uuid) for o in owners]
            ),
        )
        return (await self._session.execute(stmt.limit(1))).first() is not None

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
        return (await self.use_shared_of([owner]))[owner]

    async def use_shared_of(self, owners: Sequence[CredentialOwner]) -> dict[CredentialOwner, bool]:
        """没有设置 = 用共享凭据。"""
        out = dict.fromkeys(owners, True)
        if not out:
            return out
        rows = await self._session.execute(
            select(
                CredentialOwnerSetting.owner_kind,
                CredentialOwnerSetting.owner_uuid,
                CredentialOwnerSetting.use_shared,
            ).where(
                tuple_(CredentialOwnerSetting.owner_kind, CredentialOwnerSetting.owner_uuid).in_(
                    [(o.kind.value, o.uuid) for o in out]
                )
            )
        )
        found = {(kind, uuid): on for kind, uuid, on in rows}
        return {o: found.get((o.kind.value, o.uuid), True) for o in out}

    def add(self, row: Credential | CredentialOwnerSetting) -> None:
        self._session.add(row)

    async def remove(self, rows: Sequence[Credential]) -> None:
        ids = [r.credential_uuid for r in rows]
        if not ids:
            return
        await self._session.execute(
            delete(CredentialSlot).where(CredentialSlot.credential_uuid.in_(ids))
        )
        await self._session.execute(delete(Credential).where(Credential.credential_uuid.in_(ids)))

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
