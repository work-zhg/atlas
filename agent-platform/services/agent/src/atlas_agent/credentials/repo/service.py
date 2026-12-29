from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from atlas_tenancy import TenantSweep
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ...auth.principal import Principal
from ...db.models import Credential, KeyRegistration
from ...errors import Conflict, NotFound
from ...i18n import t
from ...outbound import CallIdentity, use_identity
from ...settings import Settings
from ..kinds import CredentialKind, Slot
from ..sites.values import RepoInstance, Site, SshEndpoint
from ..store.service import CredentialService
from ..store.values import CredentialOwner, CredentialRemoved, CredentialRotated, OwnerKind
from .client import CodeRepoClient, CodeRepoRejected, CodeRepoUnavailable, RepoAccount
from .repository import DELETE_PENDING, FAILED, REGISTERED, KeyRegistrationRepository

__all__ = ["TITLE_PREFIX", "RepoAccounts", "RepoNotConnected", "make_client", "sweep_pending"]

logger = logging.getLogger(__name__)

TITLE_PREFIX = "Atlas · "


class RepoNotConnected(Conflict):
    code = "CODEREPO_NOT_CONNECTED"


def make_client(settings: Settings) -> CodeRepoClient | None:
    if not settings.coderepo_url:
        return None
    return CodeRepoClient(settings.coderepo_url, timeout_s=settings.coderepo_timeout_s)


@dataclass(frozen=True)
class _Key:
    credential_uuid: UUID
    owner_uuid: UUID
    version: int
    name: str
    public_key: str

    @classmethod
    def of(cls, row: Credential) -> _Key:
        return cls(
            row.credential_uuid,
            row.owner_uuid,
            row.version,
            row.name,
            str((row.public or {}).get("public_key") or ""),
        )


class RepoAccounts:
    def __init__(
        self,
        session: AsyncSession,
        client: CodeRepoClient | None,
        store: CredentialService | None = None,
    ) -> None:
        self._session = session
        self._client = client
        self._store = store
        self._repo = KeyRegistrationRepository(session)

    @property
    def enabled(self) -> bool:
        return self._client is not None

    @property
    def client(self) -> CodeRepoClient:
        if self._client is None:
            raise RepoNotConnected(t("repo.notConnected"))
        return self._client

    @property
    def store(self) -> CredentialService:
        assert self._store is not None, "管理类方法要带 CredentialService"
        return self._store

    async def overview(
        self, principal: Principal, owner: CredentialOwner
    ) -> tuple[list[RepoInstance], list[RepoAccount], str | None]:
        await self.store.require(principal, owner)
        if not self.enabled or owner.kind is OwnerKind.TENANT:
            return [], [], None
        try:
            instances = await self.client.instances()
            accounts = await self.client.accounts(owner.uuid)
        except (CodeRepoUnavailable, CodeRepoRejected) as exc:
            return [], [], exc.message
        return instances, accounts, None

    async def registrations(self, ids: list[UUID]) -> dict[UUID, list[KeyRegistration]]:
        return await self._repo.of_credentials(ids)

    async def _instances(self, wanted: Iterable[str]) -> list[RepoInstance]:
        found = {i.instance_id: i for i in await self.client.instances()}
        out = []
        for instance_id in dict.fromkeys(wanted):
            if (inst := found.get(instance_id)) is None:
                raise NotFound(t("repo.noInstance"), instance_id=instance_id)
            out.append(inst)
        return out

    async def create_agent_account(
        self,
        principal: Principal,
        owner: CredentialOwner,
        agent_name: str,
        instance_id: str,
        username: str | None = None,
    ) -> tuple[RepoAccount, Credential, KeyRegistration]:
        if owner.kind is not OwnerKind.AGENT:
            raise Conflict(t("repo.personAccount"))
        await self.store.require(principal, owner)
        [inst] = await self._instances([instance_id])
        endpoint = _require_endpoint(inst)
        if not inst.can_create:
            raise Conflict(t("repo.cantCreateAccount", inst_name=inst.name))
        if not inst.healthy:
            raise Conflict(t("repo.instanceDown", inst_name=inst.name))
        account = await self.client.create_account(owner.uuid, instance_id, username)
        row = await self._key_at(owner, endpoint)
        if row is None:
            row = await self.store.add_generated_ssh(
                owner,
                (Site.of_instance(inst),),
                name=f"{inst.name} · @{account.username}"[:128],
                comment=f"Atlas · {agent_name}"[:100],
                actor=principal.uid,
                repo=True,
            )
        reg = await self._register(
            _Key.of(row), inst.instance_id, inst.name, account.username, principal.uid
        )
        return account, row, reg

    async def _key_at(self, owner: CredentialOwner, endpoint: SshEndpoint) -> Credential | None:
        slot = Slot.ssh(endpoint).text
        holder = (await self.store.repo.holders(owner, [slot])).get(slot)
        return await self.store.repo.get(holder) if holder is not None else None

    async def register(
        self, principal: Principal, credential_uuid: UUID, instance_id: str
    ) -> KeyRegistration:
        return (await self.register_many(principal, credential_uuid, [instance_id]))[0]

    async def register_many(
        self, principal: Principal, credential_uuid: UUID, instance_ids: Iterable[str]
    ) -> list[KeyRegistration]:
        row = await self.store.get(principal, credential_uuid)
        if row.kind != CredentialKind.SSH:
            raise Conflict(t("repo.sshOnly"))
        if row.owner_kind == OwnerKind.TENANT:
            raise Conflict(t("repo.sharedNotAdded"))
        instances = await self._instances(instance_ids)
        slots = (await self.store.slots([row]))[row.credential_uuid]
        for inst in instances:
            endpoint = _require_endpoint(inst)
            if Slot.ssh(endpoint).text not in slots:
                raise Conflict(t("repo.keyNotForSite", inst_name=inst.name, endpoint=endpoint))
            if not inst.can_manage_keys:
                raise Conflict(t("repo.cantManageKeys", inst_name=inst.name))
        key = _Key.of(row)
        kept = {
            r.instance_id: r
            for r in await self._repo.of_credential(key.credential_uuid)
            if r.version == key.version
        }
        todo = [
            i
            for i in instances
            if i.instance_id not in kept or kept[i.instance_id].state != REGISTERED
        ]
        accounts = (
            {a.instance_id: a for a in await self.client.accounts(row.owner_uuid)} if todo else {}
        )
        for inst in todo:
            if inst.instance_id not in accounts:
                raise Conflict(
                    t("repo.noAccount", inst_name=inst.name), instance_id=inst.instance_id
                )
        # 逐个：每个实例都是另一个代码平台，各记各的结果；一次最多 8 个（CredentialIn.register）
        for inst in todo:
            kept[inst.instance_id] = await self._register(
                key,
                inst.instance_id,
                inst.name,
                accounts[inst.instance_id].username,
                principal.uid,
                kept.get(inst.instance_id),
            )
        return [kept[i.instance_id] for i in instances]

    async def _register(
        self,
        key: _Key,
        instance_id: str,
        instance_name: str,
        username: str,
        actor: UUID,
        row: KeyRegistration | None = None,
    ) -> KeyRegistration:
        row = row or await self._repo.at(key.credential_uuid, key.version, instance_id)
        if row is None:
            row = KeyRegistration(
                credential_uuid=key.credential_uuid,
                owner_uuid=key.owner_uuid,
                version=key.version,
                instance_id=instance_id,
                state=FAILED,
                actor_uuid=actor,
            )
            self._repo.add(row)
        row.instance_name = instance_name[:100]
        row.username = username[:128]
        row.actor_uuid = actor
        try:
            remote = await self.client.add_key(
                key.owner_uuid, instance_id, key.public_key, f"{TITLE_PREFIX}{key.name}"[:255]
            )
        except (CodeRepoUnavailable, CodeRepoRejected) as exc:
            row.failed(exc.message)
            logger.info("SSH 公钥登记到 %s 失败：%s", instance_name, exc.message)
        else:
            row.registered(remote.remote_key_id)
        await self._repo.flush()
        return row

    async def _row_of(
        self, principal: Principal, credential_uuid: UUID, registration_uuid: UUID
    ) -> tuple[Credential, KeyRegistration]:
        cred = await self.store.get(principal, credential_uuid)
        row = await self._repo.get(registration_uuid)
        if row is None or row.credential_uuid != cred.credential_uuid:
            raise NotFound(t("repo.noRegistration"))
        return cred, row

    async def retry(
        self, principal: Principal, credential_uuid: UUID, registration_uuid: UUID
    ) -> KeyRegistration | None:
        cred, row = await self._row_of(principal, credential_uuid, registration_uuid)
        if row.state == DELETE_PENDING:
            return None if await self._delete(row, principal.uid) else row
        if row.state == FAILED:
            key = _Key.of(cred)
            if row.version != key.version:
                instance_id, instance_name, username = (
                    row.instance_id,
                    row.instance_name,
                    row.username,
                )
                await self._repo.remove(row)
                return await self._register(
                    key, instance_id, instance_name, username, principal.uid
                )
            return await self._register(
                key, row.instance_id, row.instance_name, row.username, principal.uid, row
            )
        return row

    async def unregister(
        self, principal: Principal, credential_uuid: UUID, registration_uuid: UUID
    ) -> KeyRegistration | None:
        _, row = await self._row_of(principal, credential_uuid, registration_uuid)
        return None if await self._delete(row, principal.uid) else row

    async def removed(self, event: CredentialRemoved, actor: UUID | None) -> None:
        # 逐个：公钥登记在不同的代码平台上，各删各的
        for row in await self._repo.of_credential(event.credential_uuid):
            await self._delete(row, actor or row.actor_uuid)

    async def rotated(self, event: CredentialRotated, actor: UUID | None) -> None:
        key = _Key(
            event.credential_uuid, event.owner.uuid, event.version, event.name, event.public_key
        )
        # 逐个：公钥登记在不同的代码平台上，各换各的
        for row in await self._repo.of_credential(event.credential_uuid):
            if row.version == event.version:
                continue
            who = actor or row.actor_uuid
            if row.state == REGISTERED and self.enabled:
                await self._register(key, row.instance_id, row.instance_name, row.username, who)
            await self._delete(row, who)

    async def _delete(self, row: KeyRegistration, actor: UUID) -> bool:
        row.actor_uuid = actor
        if row.remote_key_id is None:
            await self._repo.remove(row)
            return True
        if self._client is None:
            row.delete_pending(t("repo.notConnected"))
            await self._repo.flush()
            return False
        try:
            await self._client.delete_key(row.owner_uuid, row.instance_id, row.remote_key_id)
        except CodeRepoRejected as exc:
            if exc.status_code != 404:
                row.delete_pending(exc.message)
                await self._repo.flush()
                return False
        except CodeRepoUnavailable as exc:
            row.delete_pending(exc.message)
            await self._repo.flush()
            return False
        await self._repo.remove(row)
        await self._repo.flush()
        return True


def _require_endpoint(inst: RepoInstance) -> SshEndpoint:
    endpoint = inst.endpoint
    if endpoint is None:
        raise Conflict(t("repo.noSshAddress", inst_name=inst.name))
    return endpoint


async def sweep_pending(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> tuple[int, int]:
    client = make_client(settings)
    if client is None:
        return 0, 0

    async def fetch() -> list[tuple[UUID, UUID]]:
        async with sessionmaker() as s:
            rows = await s.execute(
                select(KeyRegistration.registration_uuid, KeyRegistration.tenant_uuid)
                .where(KeyRegistration.state == DELETE_PENDING)
                .limit(500)
            )
            return [(r[0], r[1]) for r in rows]

    done = left = 0

    async def handle(registration_uuid: UUID) -> None:
        nonlocal done, left
        async with sessionmaker() as s:
            accounts = RepoAccounts(s, client)
            row = await accounts._repo.get(registration_uuid)
            if row is None:
                return
            use_identity(CallIdentity(uid=row.actor_uuid, auth_uid=row.actor_uuid))
            try:
                gone = await accounts._delete(row, row.actor_uuid)
            finally:
                use_identity(None)
            await s.commit()
        if gone:
            done += 1
        else:
            left += 1

    await TenantSweep.each(fetch, handle)
    return done, left
