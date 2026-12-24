"""AccountService：账号的唯一入口（c4-model/coderepo/code-accounts.html）。

    查          某人在某实例的账号（只查库：已关联、已邀请）
    确保有账号   有对应就返回；没有且实例能建就按规则建、写一条已关联；GitHub 抛「没有账号，先邀请」
    建、关联、邀请
    候选        现取实例全部用户，和成员目录按邮箱比；确认写已关联，否认写已否认
    对不上的账号 一页页现取实例用户，去掉有对应的，凑够一屏就返回
    解除、停用   解除只删对应；停用写到实例（GitLab block、Gitea 禁止登录）；
                离职按对应关系逐个实例停用

★ 写实例成功后，本地的对应马上提交：后面的步骤（加成员、登记公钥）失败了，
  建好的账号和对应留着，可以再来。
★ 一个成员在一个实例上只关联一个账号；有个人号又有机器人号时，管理员选一个关联，
  其余留作对不上的账号。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from uuid import UUID

from atlas_base import utcnow
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Member, MemberDirectory
from ..errors import CodeRepoError, Conflict, Invalid, NotFound, NotSupported, Unavailable
from ..instances import (
    Capability,
    HostUser,
    Instance,
    InstanceDisconnected,
    InstanceRegistry,
    InviteState,
)
from .model import Account, LinkState
from .policies import EmailMatcher
from .provisioner import AccountProvisioner
from .repository import AccountRepository

__all__ = ["AccountService", "BlockResult", "UnmatchedPage"]

logger = logging.getLogger(__name__)


#: 对不上的账号：一次给到这么多就停
UNMATCHED_PAGE = 20
#: 对不上的账号：一次最多翻实例的几页。大多数账号都有对应时一页里剩不下几个，不能一直翻下去
UNMATCHED_HOST_PAGES = 10


@dataclass(frozen=True)
class UnmatchedPage:
    items: list[HostUser]
    #: 下一次从实例的第几页取起；None = 实例上的账号都看过了
    next_page: int | None


@dataclass(frozen=True)
class BlockResult:
    instance_uuid: UUID
    instance_name: str
    username: str
    #: done / skipped / failed
    outcome: str
    reason: str | None = None


def _found(m: Member | None) -> Member:
    if m is None:
        raise NotFound("SUBJECT_NOT_FOUND", "用户中心里没有这个成员")
    return m


def _usable(m: Member | None) -> Member:
    m = _found(m)
    if not m.active:
        raise Invalid("SUBJECT_INACTIVE", f"{m.name} 已离职（用户中心已停用），不能再给他账号")
    return m


def _has_account(instance: Instance, existing: Account) -> Conflict:
    return Conflict(
        "ACCOUNT_EXISTS",
        f"他在 {instance.name} 上已经有账号 @{existing.username}",
        account_uuid=str(existing.account_uuid),
    )


def _taken(remote: HostUser, taken: Account, holder: Member | None) -> Conflict:
    return Conflict(
        "REMOTE_ACCOUNT_TAKEN",
        f"@{remote.username} 已经关联给了 {holder.name if holder else taken.subject_uid}",
    )


def _no_remote(instance: Instance) -> NotFound:
    return NotFound("REMOTE_USER_NOT_FOUND", f"{instance.name} 上没有这个账号")


def _link(instance: Instance, member: Member, remote: HostUser, actor_uid: str) -> Account:
    """一条「已关联」：实例上本来就有的账号，不是本系统建的。"""
    return Account(
        instance_uuid=instance.instance_uuid,
        remote_user_id=remote.id,
        username=remote.username,
        subject_uid=member.uid,
        state=LinkState.LINKED.value,
        created_by_platform=False,
        linked_by=actor_uid,
        linked_at=utcnow(),
    )


class AccountService:
    def __init__(
        self, session: AsyncSession, registry: InstanceRegistry, directory: MemberDirectory
    ) -> None:
        self.session = session
        self.repo = AccountRepository(session)
        self.registry = registry
        self.directory = directory

    # ── 查（只查库）

    async def account_of(self, instance_uuid: UUID, subject_uid: str) -> Account | None:
        return await self.repo.by_subject(instance_uuid, subject_uid)

    async def accounts_of(self, subject_uid: str) -> list[Account]:
        return await self.repo.of_subject(subject_uid)

    async def of_subjects(
        self, instance_uuid: UUID, subject_uids: Collection[str]
    ) -> dict[str, Account]:
        return await self.repo.by_subjects(instance_uuid, subject_uids)

    async def of_instance(self, instance_uuid: UUID) -> list[Account]:
        return await self.repo.of_instance(instance_uuid)

    async def get(self, instance_uuid: UUID, account_uuid: UUID) -> Account:
        acc = await self.repo.get(account_uuid)
        if acc is None or acc.instance_uuid != instance_uuid:
            raise NotFound("ACCOUNT_NOT_FOUND", "没有这条账号对应")
        return acc

    async def refresh_invite(self, instance: Instance, account: Account) -> Account | None:
        """已邀请的再看时向实例查一次：接受了改成已关联；拒绝、过期了删掉这条。没有定时任务轮询。"""
        if account.link_state is not LinkState.INVITED:
            return account
        try:
            host = await self.registry.host(instance)
            state = await host.invite_state(account.remote_user_id)
        except Unavailable:
            return account  # 连不上就先按原样显示
        if state is InviteState.ACCEPTED:
            account.invite_accepted()
            await self.repo.save()
        elif state is InviteState.GONE:
            await self.repo.delete(account)
            return None
        return account

    # ── 建、关联、邀请

    async def _member(self, subject_uid: str, *, active: bool = True) -> Member:
        m = await self.directory.member(subject_uid)
        return _usable(m) if active else _found(m)

    async def _no_account_yet(self, instance: Instance, subject_uid: str) -> None:
        existing = await self.account_of(instance.instance_uuid, subject_uid)
        if existing is not None:
            raise _has_account(instance, existing)

    async def _remote_free(self, instance: Instance, remote: HostUser) -> None:
        taken = await self.repo.by_remote(instance.instance_uuid, remote.id)
        if taken is not None:
            raise _taken(remote, taken, await self.directory.member(taken.subject_uid))

    async def ensure(
        self, instance: Instance, subject_uid: str, actor_uid: str
    ) -> tuple[Account, bool]:
        """→ (账号, 是不是这次建的)。"""
        existing = await self.account_of(instance.instance_uuid, subject_uid)
        if existing is not None:
            return existing, False
        if not instance.can(Capability.CREATE_USER):
            member = await self._member(subject_uid, active=False)
            raise Conflict(
                "NO_ACCOUNT",
                f"{member.name} 在 {instance.name} 上没有关联的账号：先邀请（"
                f"{instance.host_kind.cannot_reason(Capability.CREATE_USER)}）",
                subject=subject_uid,
            )
        return await self.create(instance, subject_uid, actor_uid), True

    async def create(
        self, instance: Instance, subject_uid: str, actor_uid: str, username: str | None = None
    ) -> Account:
        await self._no_account_yet(instance, subject_uid)
        member = await self._member(subject_uid)
        host = await self.registry.host(instance, write=True)
        remote = await AccountProvisioner.create(instance, host, member, username)
        account = Account(
            instance_uuid=instance.instance_uuid,
            remote_user_id=remote.id,
            username=remote.username,
            subject_uid=subject_uid,
            state=LinkState.LINKED.value,
            created_by_platform=True,
            linked_by=actor_uid,
            linked_at=utcnow(),
        )
        self.repo.add(account)
        # 实例上已经建好了：对应马上落库，不等后面的步骤
        await self.session.commit()
        logger.info("在 %s 上为 %s 建了账号 @%s", instance.name, subject_uid, remote.username)
        return account

    async def link(
        self, instance: Instance, subject_uid: str, remote_user_id: str, actor_uid: str
    ) -> Account:
        """关联一个已有的实例账号。"""
        member = await self._member(subject_uid)
        await self._no_account_yet(instance, subject_uid)
        host = await self.registry.host(instance)
        remote = await host.user(remote_user_id)
        if remote is None:
            raise _no_remote(instance)
        await self._remote_free(instance, remote)
        rejected = await self.repo.rejected(instance.instance_uuid, remote.id, subject_uid)
        if rejected is not None:
            await self.repo.delete(rejected)
        account = _link(instance, member, remote, actor_uid)
        self.repo.add(account)
        await self.repo.save()
        return account

    async def invite(
        self, instance: Instance, subject_uid: str, username: str, actor_uid: str
    ) -> Account:
        """GitHub：邀请对方已有的账号进组织，写一条已邀请。"""
        if not username.strip():
            raise Invalid("USERNAME_REQUIRED", "要填对方在实例上的用户名")
        member = await self._member(subject_uid)
        await self._no_account_yet(instance, subject_uid)
        host = await self.registry.host(instance, write=True)
        remote = await AccountProvisioner.invite(host, username)
        await self._remote_free(instance, remote)
        state = await host.invite_state(remote.id)
        account = Account(
            instance_uuid=instance.instance_uuid,
            remote_user_id=remote.id,
            username=remote.username,
            subject_uid=member.uid,
            state=(LinkState.LINKED if state is InviteState.ACCEPTED else LinkState.INVITED).value,
            created_by_platform=False,
            linked_by=actor_uid,
            linked_at=utcnow(),
        )
        self.repo.add(account)
        await self.session.commit()
        return account

    # ── 邮箱候选

    async def candidates(self, instance: Instance) -> list[tuple[HostUser, Member]]:
        """不分页：要拿实例的全部邮箱和成员目录比。管理员点「确认邮箱匹配」时才算一次。"""
        host = await self.registry.host(instance)
        remote = await host.all_users()
        accounts = await self.repo.of_instance(instance.instance_uuid, include_rejected=True)
        return EmailMatcher.candidates(remote, await self.directory.members(), accounts)

    async def confirm(
        self, instance: Instance, pairs: Sequence[tuple[str, str]], actor_uid: str
    ) -> list[Account]:
        """确认一批「实例账号 ↔ 成员」。要核对的一次取齐，有一对不成立整批都不写。"""
        members = await self.directory.many(uid for _, uid in pairs)
        host = await self.registry.host(instance)
        remotes = {u.id: u for u in await host.all_users()}
        rows = await self.repo.of_instance(instance.instance_uuid, include_rejected=True)
        by_subject = {a.subject_uid: a for a in rows if a.link_state is not LinkState.REJECTED}
        by_remote = {a.remote_user_id: a for a in rows if a.link_state is not LinkState.REJECTED}
        rejected = {
            (a.remote_user_id, a.subject_uid): a for a in rows if a.link_state is LinkState.REJECTED
        }
        created: list[Account] = []
        # 逐个：要核对的上面已经一次取齐；只有撞了要报错时才查那个人是谁，然后就抛出去
        for remote_user_id, subject_uid in pairs:
            member = _usable(members.get(subject_uid))
            if subject_uid in by_subject:
                raise _has_account(instance, by_subject[subject_uid])
            remote = remotes.get(remote_user_id)
            if remote is None:
                raise _no_remote(instance)
            if remote_user_id in by_remote:
                taken = by_remote[remote_user_id]
                raise _taken(remote, taken, await self.directory.member(taken.subject_uid))
            account = _link(instance, member, remote, actor_uid)
            # 这一批里重复写的同一个人、同一个账号也拦住
            by_subject[subject_uid] = by_remote[remote_user_id] = account
            created.append(account)
        await self.repo.delete_many([rejected[p] for p in pairs if p in rejected])
        for account in created:
            self.repo.add(account)
        await self.repo.save()
        return created

    async def reject(
        self, instance: Instance, remote_user_id: str, subject_uid: str, actor_uid: str
    ) -> None:
        """「不是同一个人」也记一行，免得每次打开都再冒出来。"""
        if await self.repo.rejected(instance.instance_uuid, remote_user_id, subject_uid):
            return
        host = await self.registry.host(instance)
        remote = await host.user(remote_user_id)
        self.repo.add(
            Account(
                instance_uuid=instance.instance_uuid,
                remote_user_id=remote_user_id,
                username=remote.username if remote else remote_user_id,
                subject_uid=subject_uid,
                state=LinkState.REJECTED.value,
                linked_by=actor_uid,
                linked_at=utcnow(),
            )
        )
        await self.repo.save()

    # ── 对不上的账号

    async def unmatched(
        self, instance: Instance, *, q: str | None = None, page: int = 1
    ) -> UnmatchedPage:
        """从实例的第 page 页起，凑够一屏没有对应的账号；还有就给下一次从哪一页取。"""
        host = await self.registry.host(instance)
        found: list[HostUser] = []
        # 逐个：代码平台一次只给一页，下一页要不要取看这一页剩下几个
        for n in range(page, page + UNMATCHED_HOST_PAGES):
            batch = await host.users(n, q)
            linked = await self.repo.linked_remotes(
                instance.instance_uuid, [u.id for u in batch.items]
            )
            found += [u for u in batch.items if u.id not in linked]
            if not batch.more:
                return UnmatchedPage(found, None)
            if len(found) >= UNMATCHED_PAGE:
                break
        return UnmatchedPage(found, n + 1)

    # ── 解除、停用、离职

    async def unlink(self, account: Account) -> None:
        """只删本系统里的对应，实例上的账号照常能用。"""
        await self.repo.delete(account)

    async def block(self, instance: Instance, remote_user_id: str) -> None:
        """停用写到实例：账号不能再登录、拉代码。对应关系留着。"""
        if not instance.can(Capability.BLOCK_USER):
            raise NotSupported(instance.host_kind.cannot_reason(Capability.BLOCK_USER))
        host = await self.registry.host(instance, write=True)
        await host.block_user(remote_user_id)

    async def block_all(
        self, subject_uid: str, allowed: Callable[[Instance], bool]
    ) -> list[BlockResult]:
        """离职处理：按对应关系找出他在每台实例上的账号，逐个停用；一台失败不挡后面的。"""
        results: list[BlockResult] = []
        accounts = await self.repo.of_subject(subject_uid)
        instances = await self.registry.repo.many({a.instance_uuid for a in accounts})
        # 逐个：每个账号在不同的实例上，没有合成一次的办法
        for acc in accounts:
            inst = instances.get(acc.instance_uuid)
            if inst is None:
                continue
            if not allowed(inst):
                results.append(
                    BlockResult(
                        inst.instance_uuid,
                        inst.name,
                        acc.username,
                        "skipped",
                        "没有这个实例的读写权限",
                    )
                )
                continue
            if not inst.can(Capability.BLOCK_USER):
                results.append(
                    BlockResult(
                        inst.instance_uuid,
                        inst.name,
                        acc.username,
                        "skipped",
                        inst.host_kind.cannot_reason(Capability.BLOCK_USER),
                    )
                )
                continue
            try:
                await self.block(inst, acc.remote_user_id)
            except CodeRepoError as exc:
                results.append(
                    BlockResult(inst.instance_uuid, inst.name, acc.username, "failed", exc.message)
                )
                continue
            results.append(BlockResult(inst.instance_uuid, inst.name, acc.username, "done"))
        return results

    # ── 事件

    @staticmethod
    async def on_instance_disconnected(session: AsyncSession, event: InstanceDisconnected) -> None:
        """实例断开：删掉本实例的对应关系（重新接入后要重新确认）。"""
        n = await AccountRepository(session).delete_instance(event.instance_uuid)
        logger.info("实例 %s 断开，删了 %s 条账号对应", event.instance_uuid, n)
