from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from ..access import Level
from ..accounts import AccountNaming, AccountRepository
from ..accounts.policies import slug
from ..errors import CodeRepoError, Conflict, Invalid, NotFound, NotSupported
from ..i18n import t
from ..instances import (
    FileHost,
    HostAuthor,
    HostCommit,
    HostFactory,
    HostFile,
    HostRepo,
    HostStream,
    Instance,
    InstanceDisconnected,
    InstanceRepository,
    ProjectKind,
    ProjectRef,
    PushRule,
)
from .changes import Change, Write, diff, plan
from .levels import role_for
from .limits import RepoLimits, exactly
from .members import RepoMember, members_of
from .model import ManagedRepo
from .pushes import Pushes
from .repository import RepoRepository

__all__ = [
    "Head",
    "History",
    "MemberOutcome",
    "MemberResult",
    "Repos",
    "Revision",
]

logger = logging.getLogger(__name__)

_REQUEST = "Atlas-Request: "


@dataclass(frozen=True)
class Head:
    key: str
    commit: str | None
    error: str | None = None


@dataclass(frozen=True)
class Revision:
    commit: HostCommit
    message: str
    request_id: str | None

    @classmethod
    def of(cls, commit: HostCommit) -> Revision:
        text = commit.message.strip()
        body, _, last = text.rpartition("\n")
        if last.startswith(_REQUEST):
            return cls(commit, body.strip(), last.removeprefix(_REQUEST))
        return cls(commit, text, None)


@dataclass(frozen=True)
class History:
    items: list[Revision]
    more: bool


class MemberOutcome(StrEnum):
    DONE = "done"
    NO_ACCOUNT = "no_account"
    FAILED = "failed"


@dataclass(frozen=True)
class MemberResult:
    uid: str
    outcome: MemberOutcome
    reason: str | None = None


class Repos:
    def __init__(
        self, session: AsyncSession, factory: HostFactory, limits: RepoLimits, pushes: Pushes
    ) -> None:
        self.session = session
        self.rows = RepoRepository(session)
        self.instances = InstanceRepository(session)
        self.accounts = AccountRepository(session)
        self._factory = factory
        self._limits = limits
        self._pushes = pushes

    @staticmethod
    async def on_instance_disconnected(session: AsyncSession, event: InstanceDisconnected) -> None:
        n = await RepoRepository(session).delete_instance(event.instance_uuid)
        logger.info("实例 %s 断开，删了 %s 条仓库登记", event.instance_uuid, n)

    async def create(self, app: str, key: str, name: str, description: str) -> HostRepo:
        row = (await self.rows.of_app(app, [key])).get(key)
        if row is not None and row.remote_id is not None:
            there = await self._host(row)
            known = await there.repo(row.remote_id)
            await self._prepare(row, there, known)
            return known
        instance, org = await self._home()
        host = await self._factory.platform(instance)
        base = slug(name) or "repo"
        # 逐个：仓库名被占用了才试下一个
        for candidate in AccountNaming.alternatives(base, auto=True, tries=30):
            path = f"{org}/{candidate}"
            other = await self.rows.at(instance.instance_uuid, path)
            if other is not None and other is not row:
                continue
            if row is None:
                row = ManagedRepo(app=app, app_key=key, instance_uuid=instance.instance_uuid)
                self.rows.add(row)
            row.name, row.path, row.branch = candidate, path, "main"
            await self.session.commit()
            made = await host.create_repo(org, candidate, description)
            if made is None:
                left = await host.repo_at(path)
                made = left if left is not None and left.empty else None
            if made is None:
                continue
            row.remote_id, row.path, row.branch = made.id, made.path, made.default_branch
            await self.session.commit()
            await self._prepare(row, host, made)
            return made
        raise Conflict("REPO_NAME_TAKEN", t("repo.nameTaken", base=base))

    async def _prepare(self, row: ManagedRepo, host: FileHost, repo: HostRepo) -> None:
        await host.protect_history(repo.path, repo.default_branch)
        await self._pushes.subscribe(host, row)

    async def get(self, app: str, key: str) -> tuple[HostRepo, Instance]:
        row = await self._row(app, key)
        instance = await self._instance(row)
        host = await self._factory.files(instance)
        return await host.repo(_remote(row)), instance

    async def push_rule(self, app: str, key: str) -> PushRule:
        row = await self._row(app, key)
        return await (await self._host(row)).push_rule(row.path, row.branch)

    async def instance_of(self, app: str, key: str) -> Instance:
        return await self._instance(await self._row(app, key))

    async def drop_unlinked(self, app: str, key: str, username: str) -> None:
        row = await self._row(app, key)
        host = await self._host(row)
        found = await host.members(_ref(row), effective=False)
        member = next((m for m in found if m.username == username), None)
        if member is None:
            raise Conflict("NOT_DIRECT_MEMBER", t("repo.memberNotDirect"))
        if await self.accounts.by_remotes(row.instance_uuid, [member.user_id]):
            raise Conflict("ACCOUNT_LINKED", t("repo.memberLinked"))
        await host.remove_member(_ref(row), member.user_id)

    async def forget(self, app: str, key: str) -> None:
        await self.rows.delete(await self._row(app, key))

    async def heads(self, app: str, keys: Collection[str]) -> list[Head]:
        rows = await self.rows.of_app(app, keys)
        out: list[Head] = []
        # 逐个：Gitea 没有一次问几个仓库最新提交的接口；一个连不上不影响别的
        for key in keys:
            row = rows.get(key)
            if row is None or row.remote_id is None:
                out.append(Head(key, None, "REPO_NOT_FOUND"))
                continue
            try:
                out.append(Head(key, await self._head(row, await self._host(row))))
            except CodeRepoError as exc:
                out.append(Head(key, None, exc.code))
        return out

    async def tree(self, app: str, key: str, commit: str) -> list[HostFile]:
        row = await self._row(app, key)
        return await self._tree(row, await self._host(row), commit)

    async def changes(self, app: str, key: str, old: str, new: str) -> list[Change]:
        row = await self._row(app, key)
        host = await self._host(row)
        return diff(await self._tree(row, host, old), await self._tree(row, host, new))

    @asynccontextmanager
    async def open(self, app: str, key: str, commit: str, file: str) -> AsyncIterator[HostStream]:
        row = await self._row(app, key)
        host = await self._host(row)
        async with host.open_file(row.path, commit, file) as stream:
            yield stream

    async def history(
        self, app: str, key: str, start: str, *, file: str | None, page: int
    ) -> History:
        row = await self._row(app, key)
        found = await (await self._host(row)).commits(row.path, start, file=file, page=page)
        return History([Revision.of(c) for c in found.items], found.more)

    async def commit(
        self,
        app: str,
        key: str,
        *,
        request_id: str,
        author: HostAuthor,
        message: str,
        writes: Sequence[Write],
    ) -> str:
        size = sum(len(w.content or b"") for w in writes)
        self._limits.commit(size)
        row = await self._row(app, key)
        instance = await self._instance(row)
        host = await self._factory.files(instance)
        head = await self._head(row, host)
        files: Mapping[str, HostFile] = {}
        if head is not None:
            done = await self._done(row, host, head, request_id)
            if done is not None:
                return done
            files = {f.path: f for f in await self._tree(row, host, head)}
        planned = plan(files, writes)
        if head is None and any(w.large for w in planned):
            raise NotSupported(t("repo.emptyNoLarge"))
        await self._limits.room(self._factory, instance, size)
        try:
            return await host.commit(
                row.path,
                row.branch,
                author=author,
                message=f"{message.strip()}\n\n{_REQUEST}{request_id}",
                writes=planned,
            )
        except CodeRepoError as exc:
            now = await self._head(row, host)
            if now is None or now == head:
                raise
            done = await self._done(row, host, now, request_id)
            if done is not None:
                return done
            raise Conflict("FILE_STALE", t("repo.newCommits")) from exc

    @staticmethod
    async def _done(row: ManagedRepo, host: FileHost, head: str, request_id: str) -> str | None:
        recent = [Revision.of(c) for c in (await host.commits(row.path, head)).items]
        return next((r.commit.id for r in recent if r.request_id == request_id), None)

    async def store_large(
        self, app: str, key: str, sha256: str, size: int, chunks: AsyncIterator[bytes]
    ) -> None:
        self._limits.large(size)
        row = await self._row(app, key)
        instance = await self._instance(row)
        host = await self._factory.files(instance)
        await self._limits.room(self._factory, instance, size)
        repo = await host.repo(_remote(row))
        await host.store_large(repo, sha256, size, exactly(sha256, size, chunks))

    async def members(self, app: str, key: str, *, inherited: bool = False) -> list[RepoMember]:
        row = await self._row(app, key)
        instance = await self._instance(row)
        host = await self._factory.files(instance)
        return await members_of(self.accounts, instance, host, _ref(row), inherited=inherited)

    async def set_members(
        self, app: str, key: str, wanted: Mapping[str, Level]
    ) -> list[MemberResult]:
        row = await self._row(app, key)
        instance = await self._instance(row)
        host = await self._factory.files(instance)
        accounts = await self.accounts.by_subjects(row.instance_uuid, list(wanted))
        out: list[MemberResult] = []
        # 逐个：代码托管平台一次只能设一个成员；一个人没成不影响别的人
        for uid, level in wanted.items():
            account = accounts.get(uid)
            if account is None:
                done = MemberOutcome.DONE if level is Level.NONE else MemberOutcome.NO_ACCOUNT
                out.append(MemberResult(uid, done))
                continue
            try:
                if level is Level.NONE:
                    await _removed(host, _ref(row), account.remote_user_id)
                else:
                    await host.put_member(
                        _ref(row),
                        account.remote_user_id,
                        role_for(instance.host_kind, level),
                        None,
                    )
                out.append(MemberResult(uid, MemberOutcome.DONE))
            except CodeRepoError as exc:
                logger.warning("给 %s 设 %s 的角色没成：%s", uid, row.path, exc.message)
                out.append(MemberResult(uid, MemberOutcome.FAILED, exc.message))
        return out

    async def share(self, app: str, key: str, on: bool) -> None:
        row = await self._row(app, key)
        instance = await self._instance(row)
        if not instance.provided or instance.everyone_team is None:
            raise NotSupported(t("repo.noEveryoneTeam"))
        host = await self._factory.platform(instance)
        await host.share_with_team(instance.everyone_team, row.path, on)

    async def _home(self) -> tuple[Instance, str]:
        instance = await self.instances.provided()
        if instance is None or not instance.org or not instance.everyone_team:
            raise Conflict("PLATFORM_GIT_PREPARING", t("repo.platformPreparing"))
        return instance, instance.org

    async def _row(self, app: str, key: str) -> ManagedRepo:
        row = (await self.rows.of_app(app, [key])).get(key)
        if row is None or row.remote_id is None:
            raise NotFound("REPO_NOT_FOUND", t("repo.missing"))
        return row

    async def _instance(self, row: ManagedRepo) -> Instance:
        instance = await self.instances.reachable(row.instance_uuid)
        if instance is None:
            raise NotFound("INSTANCE_NOT_FOUND", t("repo.instanceGone"))
        return instance

    async def _host(self, row: ManagedRepo) -> FileHost:
        return await self._factory.files(await self._instance(row))

    async def _head(self, row: ManagedRepo, host: FileHost) -> str | None:
        head = await host.head(row.path, row.branch)
        if head is not None:
            return head
        now = await host.repo(_remote(row))
        if now.empty:
            return None
        row.path, row.branch = now.path, now.default_branch
        return await host.head(row.path, row.branch)

    async def _tree(self, row: ManagedRepo, host: FileHost, commit: str) -> list[HostFile]:
        files = await host.tree(row.path, commit, limit=self._limits.max_files)
        if files is None:
            raise Invalid(
                "REPO_TOO_LARGE",
                t("repo.tooManyFiles", count=self._limits.max_files),
                limit=self._limits.max_files,
            )
        return files


def _remote(row: ManagedRepo) -> str:
    if row.remote_id is None:
        raise NotFound("REPO_NOT_FOUND", t("repo.missing"))
    return row.remote_id


def _ref(row: ManagedRepo) -> ProjectRef:
    return ProjectRef(ProjectKind.PROJECT, _remote(row))


async def _removed(host: FileHost, ref: ProjectRef, user_id: str) -> None:
    if await host.member(ref, user_id, effective=False) is not None:
        await host.remove_member(ref, user_id)
