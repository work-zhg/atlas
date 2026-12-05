"""KeyService：公钥的唯一入口。

c4-model/coderepo/code-keys.html 的 KeyService、RemoteKey、KeyPolicy。

只做转交：把一把公钥加到某个成员在某台实例上的账号、删掉、列出来。公钥存在实例上，本系统一把也不存；
私钥更不经过这里。

    加    解析（拒收私钥）→ 先看账号上有没有同指纹的，有就直接返回它的 id（重试幂等）→ 加到实例，
          实例返回的公钥 id 交回调用方（Agent 平台存在自己那条 SSH 凭据上，删凭据时带着它来删）
    删    实例上已经没了就当成功
    列    每次从实例现取，本人直接在实例上加的也在；标题以「Atlas · 」开头的是 Agent 平台登记的
          （标题能被人改，只用来提醒，不当删除依据）
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from ..accounts import Account, AccountService, LinkState
from ..errors import Conflict, NotSupported
from ..instances import Capability, HostKey, Instance, InstanceRegistry
from .openssh import OpenSshPublicKey

__all__ = ["ATLAS_TITLE_PREFIX", "KeyPolicy", "KeyService", "RemoteKey"]

#: Agent 平台登记的公钥标题都以它开头
ATLAS_TITLE_PREFIX = "Atlas · "


@dataclass(frozen=True)
class RemoteKey:
    """实例上的一把公钥，每次现取，不落库。"""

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
    """能不能加：实例能代管公钥（GitHub 不能）；账号已关联。"""

    @staticmethod
    def check(instance: Instance, account: Account | None) -> Account:
        if not instance.can(Capability.MANAGE_KEYS):
            raise NotSupported(instance.host_kind.cannot_reason(Capability.MANAGE_KEYS))
        if account is None:
            raise Conflict("NO_ACCOUNT", f"他在 {instance.name} 上还没有账号：先关联或创建账号")
        if account.link_state is not LinkState.LINKED:
            raise Conflict("ACCOUNT_NOT_LINKED", f"@{account.username} 还在等对方接受邀请")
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
            who = f"@{holder.username}" if holder else "别的账号"
            raise Conflict(
                "KEY_TAKEN",
                f"这把公钥已经挂在 {instance.name} 的 {who} 上：一把公钥只能挂在一个账号上",
                holder=holder.username if holder else None,
            ) from exc
        return RemoteKey.of(added)

    async def remove(self, instance: Instance, subject_uid: str, remote_key_id: str) -> None:
        if not instance.can(Capability.MANAGE_KEYS):
            raise NotSupported(instance.host_kind.cannot_reason(Capability.MANAGE_KEYS))
        account = await self._account(instance.instance_uuid, subject_uid)
        if account is None:
            return  # 没有账号就没有要删的
        host = await self.registry.host(instance, write=True)
        await host.delete_key(account.remote_user_id, remote_key_id)
