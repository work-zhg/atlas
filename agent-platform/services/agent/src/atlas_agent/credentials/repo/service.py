"""RepoAccounts：凭据 · 代码仓库账号领域的唯一入口。

c4-model/agent/credentials/code-credentials-repo.html。

账号和项目权限归 coderepo 管，私钥归 Atlas 管，这里在两边之间传话：

    overview(主体)                  凭据管理页顶部：现问 coderepo 这个主体在各实例上的账号，
                                   Atlas 不存
    create_agent_account(数字员工)  一键建账号：先请 coderepo 建外部用户（用户名冲突、实例不能建这类
                                   常见失败放最前面，失败时什么都没留下）→ 这台主机上没有密钥就生成
                                   一把（凭据库，标「代码仓库」）→ 把公钥登记到账号上；登记失败账号
                                   留着，页面上重试
    register(凭据, 实例)            把一把 SSH 密钥登记到主体在这个实例的账号上，
                                   记下实例返回的公钥 id；几个实例一起用 register_many
    removed · rotated              凭据库的领域事件（CredentialEvents）：删了按公钥 id 删；
                                   换了新的一对先登记新的，再删旧的
    retry · unregister · sweep     重试失败的登记、再删待删除的；维护任务每小时 sweep 一次

★ coderepo 连不上时凭据本身照常：登记标「失败」或「待删除」，不回滚凭据。
★ 密钥按「主机:端口」对上实例：这把密钥用于的网站里要有这个实例的 SSH 地址。
★ 权限由 coderepo 再判一次（本人、数字员工的所有者、实例管理员），这里只把操作人写进请求头。
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from atlas_tenancy import TenantSweep
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ...auth.principal import Principal
from ...config import Settings
from ...db.models import Credential, CredentialRepoKey
from ...errors import Conflict, NotFound
from ...outbound import CallIdentity, use_identity
from ..kinds import CredentialKind, Slot
from ..sites.values import RepoInstance, Site, SshEndpoint
from ..store.service import CredentialService
from ..store.values import CredentialOwner, CredentialRemoved, CredentialRotated, OwnerKind
from .client import CodeRepoClient, CodeRepoRejected, CodeRepoUnavailable, RepoAccount
from .repository import DELETE_PENDING, FAILED, REGISTERED, KeyRegistrationRepository

__all__ = ["TITLE_PREFIX", "RepoAccounts", "RepoNotConnected", "make_client", "sweep_pending"]

logger = logging.getLogger(__name__)

#: 公钥在实例上的标题前缀：coderepo 的成员页据此标「来自 Atlas」
TITLE_PREFIX = "Atlas · "


class RepoNotConnected(Conflict):
    kind = "coderepo_not_connected"


def make_client(settings: Settings) -> CodeRepoClient | None:
    if not settings.coderepo_url:
        return None
    return CodeRepoClient(settings.coderepo_url, timeout_s=settings.coderepo_timeout_s)


@dataclass(frozen=True)
class _Key:
    """登记要用的那几样：哪条凭据的哪个版本、主体、公钥、名称。"""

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
    """store：凭据库（带 OwnerAccess、SiteCatalog）；只订阅事件、后台补删时可以不给。"""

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
            raise RepoNotConnected("还没有接入代码仓库")
        return self._client

    @property
    def store(self) -> CredentialService:
        assert self._store is not None, "管理类方法要带 CredentialService"
        return self._store

    # ------------------------------------------------------------------ 查

    async def overview(
        self, principal: Principal, owner: CredentialOwner
    ) -> tuple[list[RepoInstance], list[RepoAccount], str | None]:
        """→ (实例, 这个主体的账号, 出的问题)。coderepo 连不上不报错：页面提示一句，凭据照常管。"""
        await self.store.require(principal, owner)
        if not self.enabled or owner.kind is OwnerKind.TENANT:
            return [], [], None
        try:
            instances = await self.client.instances()
            accounts = await self.client.accounts(owner.uuid)
        except (CodeRepoUnavailable, CodeRepoRejected) as exc:
            return [], [], exc.message
        return instances, accounts, None

    async def registrations(self, ids: list[UUID]) -> dict[UUID, list[CredentialRepoKey]]:
        return await self._repo.of_credentials(ids)

    async def _instances(self, wanted: Iterable[str]) -> list[RepoInstance]:
        found = {i.instance_id: i for i in await self.client.instances()}
        out = []
        for instance_id in dict.fromkeys(wanted):
            if (inst := found.get(instance_id)) is None:
                raise NotFound("代码仓库里没有这个实例", instance_id=instance_id)
            out.append(inst)
        return out

    # ------------------------------------------------------------------ 建账号、登记

    async def create_agent_account(
        self,
        principal: Principal,
        owner: CredentialOwner,
        agent_name: str,
        instance_id: str,
        username: str | None = None,
    ) -> tuple[RepoAccount, Credential, CredentialRepoKey]:
        if owner.kind is not OwnerKind.AGENT:
            raise Conflict("人的代码仓库账号要找代码仓库管理员创建")
        await self.store.require(principal, owner)
        [inst] = await self._instances([instance_id])
        endpoint = _require_endpoint(inst)
        if not inst.can_create:
            raise Conflict(
                f"{inst.name} 不能用接口建账号：请先手工注册一个机器人账号，再请管理员邀请"
            )
        if not inst.healthy:
            raise Conflict(f"{inst.name} 现在连接失败，暂时建不了账号")
        # ① 先建账号：最常见的失败都在这一步，失败时什么都没留下
        account = await self.client.create_account(owner.uuid, instance_id, username)
        # ② 这台主机上已经有一把就用它（同一主体同一主机只有一把），没有才生成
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
        # ③ 登记公钥；失败只记在登记上，账号和密钥都留着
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
    ) -> CredentialRepoKey:
        return (await self.register_many(principal, credential_uuid, [instance_id]))[0]

    async def register_many(
        self, principal: Principal, credential_uuid: UUID, instance_ids: Iterable[str]
    ) -> list[CredentialRepoKey]:
        """一把密钥登记到几个实例。先全部核对（有一个不行就都不登记），再逐个实例加公钥。"""
        row = await self.store.get(principal, credential_uuid)
        if row.kind != CredentialKind.SSH:
            raise Conflict("只有 SSH 密钥能登记到代码仓库账号")
        if row.owner_kind == OwnerKind.TENANT:
            raise Conflict("共享凭据不登记到个人账号")
        instances = await self._instances(instance_ids)
        slots = (await self.store.slots([row]))[row.credential_uuid]
        for inst in instances:
            endpoint = _require_endpoint(inst)
            if Slot.ssh(endpoint).text not in slots:
                raise Conflict(
                    f"这把密钥没有用于 {inst.name}（{endpoint}）：先在「用于哪些网站」里选上它"
                )
            if not inst.can_manage_keys:
                raise Conflict(f"{inst.name} 不能代管公钥：请在它的网页设置里自己添加")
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
                    f"还没有 {inst.name} 的账号：先关联或创建账号", instance_id=inst.instance_id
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
        row: CredentialRepoKey | None = None,
    ) -> CredentialRepoKey:
        row = row or await self._repo.at(key.credential_uuid, key.version, instance_id)
        if row is None:
            row = CredentialRepoKey(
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
            row.state, row.error = FAILED, exc.message[:256]
            logger.info("SSH 公钥登记到 %s 失败：%s", instance_name, exc.message)
        else:
            row.state, row.error, row.remote_key_id = REGISTERED, None, remote.remote_key_id
        await self._repo.flush()
        return row

    # ------------------------------------------------------------------ 重试、撤销

    async def _row_of(
        self, principal: Principal, credential_uuid: UUID, registration_uuid: UUID
    ) -> tuple[Credential, CredentialRepoKey]:
        cred = await self.store.get(principal, credential_uuid)
        row = await self._repo.get(registration_uuid)
        if row is None or row.credential_uuid != cred.credential_uuid:
            raise NotFound("没有这条登记")
        return cred, row

    async def retry(
        self, principal: Principal, credential_uuid: UUID, registration_uuid: UUID
    ) -> CredentialRepoKey | None:
        """失败的重新登记（已经换过版本的登记新版本）；待删除的再删一次。

        → 还在的那一行；删掉了为空。"""
        cred, row = await self._row_of(principal, credential_uuid, registration_uuid)
        if row.state == DELETE_PENDING:
            return None if await self._delete(row, principal.uid) else row
        if row.state == FAILED:
            key = _Key.of(cred)
            if row.version != key.version:  # 登记失败后又换过一对：登记新版本，旧的那行去掉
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
    ) -> CredentialRepoKey | None:
        """从实例上删掉这把公钥（密钥本身不动）。→ 删不掉时那一行（待删除），删掉了为空。"""
        _, row = await self._row_of(principal, credential_uuid, registration_uuid)
        return None if await self._delete(row, principal.uid) else row

    # ------------------------------------------------------------------ 凭据库的领域事件

    async def removed(self, event: CredentialRemoved, actor: UUID | None) -> None:
        # 逐个：公钥登记在不同的代码平台上，各删各的
        for row in await self._repo.of_credential(event.credential_uuid):
            await self._delete(row, actor or row.actor_uuid)

    async def rotated(self, event: CredentialRotated, actor: UUID | None) -> None:
        """换了新的一对：先登记新的，再删旧的 —— 中间没有一段「账号上没有可用公钥」的时间。"""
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

    async def _delete(self, row: CredentialRepoKey, actor: UUID) -> bool:
        """按公钥 id 删实例上的公钥。→ 删掉了（或本来就没登记上）为真；连不上、被拒标「待删除」。"""
        row.actor_uuid = actor
        if row.remote_key_id is None:
            await self._repo.remove(row)
            return True
        if self._client is None:
            row.state, row.error = DELETE_PENDING, "还没有接入代码仓库"
            await self._repo.flush()
            return False
        try:
            await self._client.delete_key(row.owner_uuid, row.instance_id, row.remote_key_id)
        except CodeRepoRejected as exc:
            if exc.status_code != 404:  # 实例断开了：本系统不再管它，实例上的东西本来也不动
                row.state, row.error = DELETE_PENDING, exc.message[:256]
                await self._repo.flush()
                return False
        except CodeRepoUnavailable as exc:
            row.state, row.error = DELETE_PENDING, exc.message[:256]
            await self._repo.flush()
            return False
        await self._repo.remove(row)
        await self._repo.flush()
        return True


def _require_endpoint(inst: RepoInstance) -> SshEndpoint:
    endpoint = inst.endpoint
    if endpoint is None:
        raise Conflict(f"{inst.name} 没有 SSH 地址：请代码仓库管理员测试一次连接")
    return endpoint


async def sweep_pending(
    settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]
) -> tuple[int, int]:
    """维护任务：待删除的登记再删一次（以最近一次操作人的身份）。→ (删掉的, 还没删掉的)。"""
    client = make_client(settings)
    if client is None:
        return 0, 0

    async def fetch() -> list[tuple[UUID, UUID]]:
        async with sessionmaker() as s:
            rows = await s.execute(
                select(CredentialRepoKey.registration_uuid, CredentialRepoKey.tenant_uuid)
                .where(CredentialRepoKey.state == DELETE_PENDING)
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

    # 跨租户巡检的固定写法：系统范围里只取（登记, 租户），逐条进入各自的租户处理
    await TenantSweep.each(fetch, handle)
    return done, left
