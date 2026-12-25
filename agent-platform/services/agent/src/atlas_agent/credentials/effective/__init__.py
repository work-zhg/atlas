from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from ...db.models import Credential
from ..kinds import CredentialKind, CredentialKinds, DeliveryRoute
from ..store.repository import CredentialRepository
from ..store.values import CredentialOwner, OwnerKind

__all__ = [
    "CredentialSubject",
    "EffectiveCredentials",
    "EffectiveItem",
    "EffectiveSet",
    "Override",
    "OverridePolicy",
]

OWN = "own"
SHARED = "shared"


@dataclass(frozen=True)
class CredentialSubject:
    owner: CredentialOwner

    @classmethod
    def of(cls, thread: Any) -> CredentialSubject:
        kind = OwnerKind.AGENT if thread.owned_by_agent else OwnerKind.USER
        return cls(CredentialOwner(kind, thread.owner_uuid))


@dataclass(frozen=True)
class EffectiveItem:
    row: Credential
    source: str
    slots: tuple[str, ...]

    @property
    def kind(self) -> CredentialKind:
        return CredentialKind(self.row.kind)


@dataclass(frozen=True)
class Override:
    shared: Credential
    by: Credential
    full: bool


@dataclass(frozen=True)
class EffectiveSet:
    items: tuple[EffectiveItem, ...] = ()
    overridden: tuple[Override, ...] = field(default=())

    def by_route(self, route: DeliveryRoute) -> list[EffectiveItem]:
        return [i for i in self.items if CredentialKinds.delivery_of(i.kind) is route]

    def empty(self) -> bool:
        return not self.items


class OverridePolicy:
    @staticmethod
    def merge(
        own: Sequence[tuple[Credential, Sequence[str]]],
        shared: Sequence[tuple[Credential, Sequence[str]]],
        *,
        use_shared: bool,
    ) -> EffectiveSet:
        items = [EffectiveItem(row, OWN, tuple(slots)) for row, slots in own]
        taken: dict[str, Credential] = {s: row for row, slots in own for s in slots}
        overridden: list[Override] = []
        if use_shared:
            for row, slots in shared:
                left = tuple(s for s in slots if s not in taken)
                by = next((taken[s] for s in slots if s in taken), None)
                if by is not None:
                    overridden.append(Override(row, by, full=not left))
                if left:
                    items.append(EffectiveItem(row, SHARED, left))
        return EffectiveSet(tuple(items), tuple(overridden))


class EffectiveCredentials:
    def __init__(self, session: AsyncSession) -> None:
        self._repo = CredentialRepository(session)

    async def for_run(self, thread: Any) -> EffectiveSet:
        return await self.for_subject(CredentialSubject.of(thread).owner)

    async def for_subject(self, owner: CredentialOwner) -> EffectiveSet:
        shared_owner = CredentialOwner.tenant(TenantScope.require())
        use_shared = owner.kind is not OwnerKind.AGENT or await self._repo.use_shared(owner)
        owners = [owner, shared_owner] if use_shared else [owner]
        rows = await self._repo.enabled_of(owners)
        slots = await self._repo.slots_of(r.credential_uuid for r in rows)

        def pick(o: CredentialOwner) -> list[tuple[Credential, list[str]]]:
            return [
                (r, slots[r.credential_uuid])
                for r in rows
                if r.owner_kind == o.kind.value and r.owner_uuid == o.uuid
            ]

        return OverridePolicy.merge(pick(owner), pick(shared_owner), use_shared=use_shared)

    async def overrides(self, owner: CredentialOwner) -> dict[UUID, Override]:
        shared_owner = CredentialOwner.tenant(TenantScope.require())
        rows = await self._repo.enabled_of([owner, shared_owner])
        slots = await self._repo.slots_of(r.credential_uuid for r in rows)
        own = [(r, slots[r.credential_uuid]) for r in rows if r.owner_kind == owner.kind.value]
        shared = [
            (r, slots[r.credential_uuid]) for r in rows if r.owner_kind == OwnerKind.TENANT.value
        ]
        merged = OverridePolicy.merge(own, shared, use_shared=True)
        return {o.shared.credential_uuid: o for o in merged.overridden}
