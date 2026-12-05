"""凭据 · 生效领域（c4-model/agent/credentials/code-credentials-effective.html）。

这一轮这个智能体能用哪些凭据：先看以谁的身份运行（主体），取主体启用的凭据，再并入租户的共享凭据
（数字员工关了「使用共享凭据」就不并入），同一个槽主体自己的覆盖共享的。

    EffectiveCredentials   唯一入口：for_run · for_subject · overrides
    CredentialSubject      这一轮以谁的身份运行：会话的文件主体（人或数字员工）
    OverridePolicy         合并规则
    EffectiveSet           结果：每条记着来源和这一轮实际占的槽；还有被覆盖的共享凭据

★ 结果只取决于主体，和是哪个智能体、哪个会话无关：以人为权限的沙箱按人共享，几个会话轮流整份
  覆盖同一个沙箱，结果因会话而异就会互相冲掉。
★ 每轮重新算，不缓存：停用、删除、改开关都在下一轮生效。
"""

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
    """这一轮以谁的身份运行：会话的文件主体（以人为权限是使用者本人，以数字员工为权限是数字员工；
    建会话时定、子会话照搬根会话）。本机 CLI、评测档不下发，由调用方判断。"""

    owner: CredentialOwner

    @classmethod
    def of(cls, thread: Any) -> CredentialSubject:
        kind = OwnerKind.AGENT if thread.owned_by_agent else OwnerKind.USER
        return cls(CredentialOwner(kind, thread.owner_uuid))


@dataclass(frozen=True)
class EffectiveItem:
    row: Credential
    #: own | shared
    source: str
    #: 这一轮实际占的槽：共享的一条被覆盖了一部分时，只剩没被覆盖的
    slots: tuple[str, ...]

    @property
    def kind(self) -> CredentialKind:
        return CredentialKind(self.row.kind)


@dataclass(frozen=True)
class Override:
    """一条共享凭据被主体自己的哪一条覆盖了；full = 全部槽都被覆盖（这一轮整条不用）。"""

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
    """只要启用的（调用方取的就是启用的）；不用共享就不要共享的；同一个槽主体自己的覆盖共享的；
    一条凭据占几个槽时，只要还有没被覆盖的槽，整条照样保留，只是被覆盖的那个槽用主体自己的。"""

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
        """thread：这一轮所在的会话（db.models.Thread）。"""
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
        """凭据管理页：共享凭据里哪些被这个主体自己的覆盖了（不管开关：页面上照样说明）。"""
        shared_owner = CredentialOwner.tenant(TenantScope.require())
        rows = await self._repo.enabled_of([owner, shared_owner])
        slots = await self._repo.slots_of(r.credential_uuid for r in rows)
        own = [(r, slots[r.credential_uuid]) for r in rows if r.owner_kind == owner.kind.value]
        shared = [
            (r, slots[r.credential_uuid]) for r in rows if r.owner_kind == OwnerKind.TENANT.value
        ]
        merged = OverridePolicy.merge(own, shared, use_shared=True)
        return {o.shared.credential_uuid: o for o in merged.overridden}
