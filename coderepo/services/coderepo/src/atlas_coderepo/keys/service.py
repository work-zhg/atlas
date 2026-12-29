from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ..accounts import Account, AccountService, LinkState
from ..errors import Conflict, NotSupported
from ..i18n import t
from ..instances import Capability, HostKey, Instance, InstanceRegistry
from .openssh import OpenSshPublicKey

__all__ = ["ATLAS_TITLE_PREFIX", "KeyPolicy", "KeyService", "RemoteKey"]

ATLAS_TITLE_PREFIX = "Atlas · "


@dataclass(frozen=True)
class RemoteKey:
    id: str
    title: str
    fingerprint: str | None
    type_label: str | None
    created_at: datetime | None

    @property
    def from_atlas(self) -> bool:
        return self.title.startswith(ATLAS_TITLE_PREFIX)

    @classmethod
    def of(cls, k: HostKey) -> RemoteKey:
        parsed = OpenSshPublicKey.try_parse(k.key)
        return cls(
            id=k.id,
            title=k.title,
            fingerprint=parsed.fingerprint() if parsed else None,
            type_label=parsed.label() if parsed else None,
            created_at=k.created_at,
        )


class KeyPolicy:
    @staticmethod
    def check(instance: Instance, account: Account | None) -> Account:
        if not instance.can(Capability.MANAGE_KEYS):
            raise NotSupported(instance.host_kind.cannot_reason(Capability.MANAGE_KEYS))
        if account is None:
            raise Conflict("NO_ACCOUNT", t("key.noAccount", instance=instance.title))
        if account.link_state is not LinkState.LINKED:
            raise Conflict("ACCOUNT_NOT_LINKED", t("key.invitePending", username=account.username))
        return account


class KeyService:
    def __init__(self, registry: InstanceRegistry, accounts: AccountService) -> None:
        self.registry = registry
        self.accounts = accounts

    async def _account(self, instance_uuid: UUID, subject_uid: str) -> Account | None:
        return await self.accounts.account_of(instance_uuid, subject_uid)

    async def list(self, instance: Instance, subject_uid: str) -> list[RemoteKey]:
        account = KeyPolicy.check(
            instance, await self._account(instance.instance_uuid, subject_uid)
        )
        host = await self.registry.host(instance)
        return [RemoteKey.of(k) for k in await host.keys(account.remote_user_id)]

    async def add(
        self, instance: Instance, subject_uid: str, text: str, title: str | None = None
    ) -> RemoteKey:
        account = KeyPolicy.check(
            instance, await self._account(instance.instance_uuid, subject_uid)
        )
        key = OpenSshPublicKey.parse(text)
        fingerprint = key.fingerprint()
        host = await self.registry.host(instance, write=True)
        for existing in await host.keys(account.remote_user_id):
            parsed = OpenSshPublicKey.try_parse(existing.key)
            if parsed is not None and parsed.fingerprint() == fingerprint:
                return RemoteKey.of(existing)
        name = ((title or "").strip() or key.comment or fingerprint)[:255]
        try:
            added = await host.add_key(account.remote_user_id, name, key.line())
        except Conflict as exc:
            if exc.code != "KEY_TAKEN":
                raise
            holder = await host.key_holder(fingerprint)
            who = f"@{holder.username}" if holder else t("key.anotherAccount")
            raise Conflict(
                "KEY_TAKEN",
                t("key.takenBy", instance=instance.title, who=who),
                holder=holder.username if holder else None,
            ) from exc
        return RemoteKey.of(added)

    async def remove(self, instance: Instance, subject_uid: str, remote_key_id: str) -> None:
        if not instance.can(Capability.MANAGE_KEYS):
            raise NotSupported(instance.host_kind.cannot_reason(Capability.MANAGE_KEYS))
        account = await self._account(instance.instance_uuid, subject_uid)
        if account is None:
            return
        host = await self.registry.host(instance, write=True)
        await host.delete_key(account.remote_user_id, remote_key_id)
