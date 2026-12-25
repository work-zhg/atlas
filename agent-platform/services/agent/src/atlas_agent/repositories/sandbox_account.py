from __future__ import annotations

import builtins
from datetime import UTC, datetime
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import ColumnElement, delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..caching import MISS, ExpiringCache
from ..db.models import SandboxAccountRow, SandboxBindingRow, UserSandboxRow
from ..db.session import fetch_one
from ..sandbox.provisioning.model import (
    BizRef,
    BizType,
    SandboxAccount,
    SandboxBinding,
    SandboxStatus,
    UserSandbox,
)

__all__ = ["AccountConflict", "SandboxAccountRepository", "forget_cached"]

_CACHE: ExpiringCache[tuple[str, UUID], UserSandbox | None] = ExpiringCache(10_000)
_USER_CACHE: ExpiringCache[tuple[UUID, str], UserSandbox | None] = ExpiringCache(10_000)


class AccountConflict(RuntimeError):
    pass


def forget_cached(*bizs: BizRef) -> None:
    for biz in bizs:
        _CACHE.pop((biz.biz_type.value, biz.biz_id))
        _USER_CACHE.pop((biz.user_uuid, biz.biz_type.value))


class SandboxAccountRepository:
    def __init__(self, session: AsyncSession, *, cache_s: float = 2.0) -> None:
        self._session = session
        self._cache_s = cache_s

    async def load(self, user_uuid: UUID) -> SandboxAccount:
        row = await fetch_one(
            self._session, SandboxAccountRow, SandboxAccountRow.user_uuid == user_uuid
        )
        sandboxes = await self._sandboxes(UserSandboxRow.user_uuid == user_uuid)
        if row is None:
            return SandboxAccount(user_uuid, version=0, sandboxes=sandboxes, persisted=False)
        return SandboxAccount(user_uuid, version=row.version, sandboxes=sandboxes, persisted=True)

    async def save(self, account: SandboxAccount) -> None:
        now = datetime.now(UTC)
        if not account.persisted:
            self._session.add(SandboxAccountRow(user_uuid=account.user_uuid, version=1))
            try:
                await self._session.flush()
            except IntegrityError as exc:
                raise AccountConflict(f"{account.user_uuid} 的账户刚被别人建了") from exc
        else:
            result = await self._session.execute(
                update(SandboxAccountRow)
                .where(
                    SandboxAccountRow.user_uuid == account.user_uuid,
                    SandboxAccountRow.version == account.version,
                )
                .values(version=account.version + 1, updated_at=now)
            )
            if affected(result) != 1:
                raise AccountConflict(f"{account.user_uuid} 的账户被别人改过了")

        rows = {
            r.sandbox_uuid: r
            for r in await self._session.scalars(
                select(UserSandboxRow).where(UserSandboxRow.user_uuid == account.user_uuid)
            )
        }
        desired = {s.sandbox_uuid: s for s in account.sandboxes}
        gone = [u for u in rows if u not in desired]
        if gone:
            await self._session.execute(
                delete(UserSandboxRow).where(UserSandboxRow.sandbox_uuid.in_(gone))
            )
            await self._session.execute(
                delete(SandboxBindingRow).where(SandboxBindingRow.sandbox_uuid.in_(gone))
            )
        for sandbox_uuid, sb in desired.items():
            row = rows.get(sandbox_uuid)
            if row is None:
                self._session.add(
                    UserSandboxRow(
                        sandbox_uuid=sb.sandbox_uuid,
                        user_uuid=sb.user_uuid,
                        template_code=sb.template_code,
                        image=sb.image,
                        status=sb.status.value,
                        ready_at=sb.ready_at,
                        created_at=sb.created_at,
                        share_key=sb.share_key,
                    )
                )
            elif row.status != sb.status.value or row.ready_at != sb.ready_at:
                row.status, row.ready_at, row.updated_at = sb.status.value, sb.ready_at, now
        if desired:
            bound = {
                (r.sandbox_uuid, r.biz_type, r.biz_id): r
                for r in await self._session.scalars(
                    select(SandboxBindingRow).where(
                        SandboxBindingRow.sandbox_uuid.in_(list(desired))
                    )
                )
            }
            want = {
                (sb.sandbox_uuid, b.biz.biz_type.value, b.biz.biz_id): b
                for sb in desired.values()
                for b in sb.bindings
            }
            dropped = [r.id for key, r in bound.items() if key not in want]
            if dropped:
                await self._session.execute(
                    delete(SandboxBindingRow).where(SandboxBindingRow.id.in_(dropped))
                )
            for key, b in want.items():
                if key not in bound:
                    self._session.add(
                        SandboxBindingRow(
                            sandbox_uuid=key[0],
                            biz_type=key[1],
                            biz_id=key[2],
                            bound_at=b.bound_at,
                            slot=b.slot,
                        )
                    )
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise AccountConflict("业务已经绑在别的沙箱上了") from exc
        account.version += 1
        account.persisted = True
        forget_cached(*(b.biz for sb in account.sandboxes for b in sb.bindings))

    async def by_biz(self, biz: BizRef, *, fresh: bool = False) -> UserSandbox | None:
        key = (biz.biz_type.value, biz.biz_id)
        if not fresh and (hit := _CACHE.get(key)) is not MISS:
            return hit
        binding = await fetch_one(
            self._session,
            SandboxBindingRow,
            SandboxBindingRow.biz_type == biz.biz_type.value,
            SandboxBindingRow.biz_id == biz.biz_id,
        )
        found = None
        if binding is not None:
            sandboxes = await self._sandboxes(UserSandboxRow.sandbox_uuid == binding.sandbox_uuid)
            found = sandboxes[0] if sandboxes else None
        _CACHE.put(key, found, self._cache_s)
        return found

    async def ready_of_user(self, user_uuid: UUID, biz_type: BizType) -> UserSandbox | None:
        key = (user_uuid, biz_type.value)
        if (hit := _USER_CACHE.get(key)) is not MISS:
            return hit
        found = next(
            (
                sb
                for sb in await self._sandboxes(
                    UserSandboxRow.user_uuid == user_uuid,
                    UserSandboxRow.status == SandboxStatus.READY.value,
                )
                if any(b.biz.biz_type is biz_type for b in sb.bindings)
            ),
            None,
        )
        _USER_CACHE.put(key, found, self._cache_s)
        return found

    async def describe(self, sandbox_uuid: UUID) -> UserSandbox | None:
        sandboxes = await self._sandboxes(UserSandboxRow.sandbox_uuid == sandbox_uuid)
        return sandboxes[0] if sandboxes else None

    async def owner_of(self, sandbox_uuid: UUID) -> UUID | None:
        row = await fetch_one(
            self._session, UserSandboxRow, UserSandboxRow.sandbox_uuid == sandbox_uuid
        )
        return row.user_uuid if row is not None else None

    async def bindings(self, biz_type: BizType) -> builtins.list[tuple[BizRef, UserSandbox]]:
        rows = await self._session.execute(
            select(SandboxBindingRow, UserSandboxRow)
            .join(UserSandboxRow, UserSandboxRow.sandbox_uuid == SandboxBindingRow.sandbox_uuid)
            .where(SandboxBindingRow.biz_type == biz_type.value)
            .order_by(SandboxBindingRow.id)
        )
        out = []
        for binding, sb in rows.all():
            biz = BizRef(BizType(binding.biz_type), binding.biz_id, sb.user_uuid)
            out.append((biz, _sandbox(sb, [SandboxBinding(biz, binding.bound_at, binding.slot)])))
        return out

    async def retiring(self) -> builtins.list[UserSandbox]:
        return await self._sandboxes(UserSandboxRow.status == SandboxStatus.RETIRING.value)

    async def sandbox_uuids(self) -> set[UUID]:
        return set(await self._session.scalars(select(UserSandboxRow.sandbox_uuid)))

    async def _sandboxes(self, *where: ColumnElement[bool]) -> builtins.list[UserSandbox]:
        rows = builtins.list(
            await self._session.scalars(
                select(UserSandboxRow).where(*where).order_by(UserSandboxRow.id)
            )
        )
        if not rows:
            return []
        bindings: dict[UUID, builtins.list[SandboxBinding]] = {r.sandbox_uuid: [] for r in rows}
        owners = {r.sandbox_uuid: r.user_uuid for r in rows}
        for b in await self._session.scalars(
            select(SandboxBindingRow)
            .where(SandboxBindingRow.sandbox_uuid.in_(builtins.list(bindings)))
            .order_by(SandboxBindingRow.id)
        ):
            biz = BizRef(BizType(b.biz_type), b.biz_id, owners[b.sandbox_uuid])
            bindings[b.sandbox_uuid].append(SandboxBinding(biz, b.bound_at, b.slot))
        return [_sandbox(r, bindings[r.sandbox_uuid]) for r in rows]


def _sandbox(row: UserSandboxRow, bindings: builtins.list[SandboxBinding]) -> UserSandbox:
    return UserSandbox(
        sandbox_uuid=row.sandbox_uuid,
        user_uuid=row.user_uuid,
        template_code=row.template_code,
        image=row.image,
        status=SandboxStatus(row.status),
        bindings=bindings,
        created_at=row.created_at,
        ready_at=row.ready_at,
        share_key=row.share_key,
    )
