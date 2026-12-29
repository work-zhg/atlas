from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from atlas_servicekit import affected
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .model import ACTIVE_STATES, Account, LinkState

__all__ = ["AccountRepository"]


class AccountRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, account_uuid: UUID) -> Account | None:
        return await self.session.scalar(
            select(Account).where(Account.account_uuid == account_uuid)
        )

    async def by_subject(self, instance_uuid: UUID, subject_uid: str) -> Account | None:
        return await self.session.scalar(
            select(Account).where(
                Account.instance_uuid == instance_uuid,
                Account.subject_uid == subject_uid,
                Account.state.in_(ACTIVE_STATES),
            )
        )

    async def by_subjects(
        self, instance_uuid: UUID, subject_uids: Collection[str]
    ) -> dict[str, Account]:
        if not subject_uids:
            return {}
        rows = await self.session.scalars(
            select(Account).where(
                Account.instance_uuid == instance_uuid,
                Account.subject_uid.in_(subject_uids),
                Account.state.in_(ACTIVE_STATES),
            )
        )
        return {a.subject_uid: a for a in rows}

    async def by_remote(self, instance_uuid: UUID, remote_user_id: str) -> Account | None:
        return await self.session.scalar(
            select(Account).where(
                Account.instance_uuid == instance_uuid,
                Account.remote_user_id == remote_user_id,
                Account.state.in_(ACTIVE_STATES),
            )
        )

    async def by_remotes(
        self, instance_uuid: UUID, remote_user_ids: Collection[str]
    ) -> dict[str, Account]:
        if not remote_user_ids:
            return {}
        rows = await self.session.scalars(
            select(Account).where(
                Account.instance_uuid == instance_uuid,
                Account.remote_user_id.in_(remote_user_ids),
                Account.state.in_(ACTIVE_STATES),
            )
        )
        return {a.remote_user_id: a for a in rows}

    async def linked_remotes(
        self, instance_uuid: UUID, remote_user_ids: Collection[str]
    ) -> set[str]:
        if not remote_user_ids:
            return set()
        return set(
            await self.session.scalars(
                select(Account.remote_user_id).where(
                    Account.instance_uuid == instance_uuid,
                    Account.remote_user_id.in_(remote_user_ids),
                    Account.state.in_(ACTIVE_STATES),
                )
            )
        )

    async def rejected(
        self, instance_uuid: UUID, remote_user_id: str, subject_uid: str
    ) -> Account | None:
        return await self.session.scalar(
            select(Account).where(
                Account.instance_uuid == instance_uuid,
                Account.remote_user_id == remote_user_id,
                Account.subject_uid == subject_uid,
                Account.state == LinkState.REJECTED.value,
            )
        )

    async def of_instance(
        self, instance_uuid: UUID, *, include_rejected: bool = False
    ) -> list[Account]:
        stmt = select(Account).where(Account.instance_uuid == instance_uuid)
        if not include_rejected:
            stmt = stmt.where(Account.state.in_(ACTIVE_STATES))
        return list(await self.session.scalars(stmt.order_by(Account.id)))

    async def of_subject(self, subject_uid: str) -> list[Account]:
        return list(
            await self.session.scalars(
                select(Account)
                .where(Account.subject_uid == subject_uid, Account.state.in_(ACTIVE_STATES))
                .order_by(Account.id)
            )
        )

    async def tokens_of(self, subject_uid: str) -> list[Account]:
        return list(
            await self.session.scalars(
                select(Account)
                .where(
                    Account.subject_uid == subject_uid,
                    Account.state == LinkState.LINKED.value,
                    Account.token_kms.is_not(None),
                    Account.suspended.is_(False),
                )
                .order_by(Account.id)
            )
        )

    def add(self, account: Account) -> None:
        self.session.add(account)

    async def save(self) -> None:
        await self.session.flush()

    async def delete_many(self, accounts: Collection[Account]) -> None:
        if not accounts:
            return
        await self.session.execute(
            delete(Account).where(Account.account_uuid.in_([a.account_uuid for a in accounts]))
        )

    async def delete(self, account: Account) -> None:
        await self.session.delete(account)
        await self.session.flush()

    async def delete_instance(self, instance_uuid: UUID) -> int:
        result = await self.session.execute(
            delete(Account)
            .where(Account.instance_uuid == instance_uuid)
            .execution_options(synchronize_session=False)
        )
        return affected(result)
