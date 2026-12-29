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
)
from .changes import Change, Write, diff, plan
from .levels import level_of, role_for
from .model import ManagedRepo
from .repository import RepoRepository

__all__ = [
    "Head",
    "History",
    "MemberOutcome",
    "MemberResult",
    "RepoMember",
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


@dataclass(frozen=True)
class RepoMember:
    uid: str | None
    username: str
    level: Level
    role: str


class Repos:
    def __init__(
        self, session: AsyncSession, factory: HostFactory, *, max_files: int, max_commit_bytes: int
    ) -> None:
        self.session = session
        self.rows = RepoRepository(session)
        self.instances = InstanceRepository(session)
        self.accounts = AccountRepository(session)
        self._factory = factory
        self._max_files = max_files
        self._max_commit_bytes = max_commit_bytes

    @staticmethod
    async def on_instance_disconnected(session: AsyncSession, event: InstanceDisconnected) -> None:
        n = await RepoRepository(session).delete_instance(event.instance_uuid)
        logger.info("实例 %s 断开，删了 %s 条仓库登记", event.instance_uuid, n)

    async def create(self, app: str, key: str, name: str, description: str) -> HostRepo:
        row = (await self.rows.of_app(app, [key])).get(key)
        if row is not None and row.remote_id is not None:
            there = await self._host(row)
            known = await there.repo(row.remote_id)
            await there.protect_history(known.path, known.default_branch)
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
            await host.protect_history(made.path, made.default_branch)
            return made
        raise Conflict("REPO_NAME_TAKEN", f"仓库名 {base} 和加了数字后缀的都被占用了")

    async def get(self, app: str, key: str) -> tuple[HostRepo, Instance]:
        row = await self._row(app, key)
        instance = await self._instance(row)
        host = await self._factory.files(instance)
        return await host.repo(_remote(row)), instance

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
        if size > self._max_commit_bytes:
            raise Invalid(
                "COMMIT_TOO_LARGE",
                f"这次提交的内容有 {size} 字节，最多 {self._max_commit_bytes} 字节",
            )
        row = await self._row(app, key)
        host = await self._host(row)
        head = await self._head(row, host)
        files: Mapping[str, HostFile] = {}
        if head is not None:
            recent = [Revision.of(c) for c in (await host.commits(row.path, head)).items]
            done = next((r for r in recent if r.request_id == request_id), None)
            if done is not None:
                return done.commit.id
            files = {f.path: f for f in await self._tree(row, host, head)}
        planned = plan(files, writes)
        try:
            return await host.commit(
                row.path,
                row.branch,
                author=author,
                message=f"{message.strip()}\n\n{_REQUEST}{request_id}",
                writes=planned,
            )
        except CodeRepoError as exc:
            if exc.status_code < 500 and await self._head(row, host) != head:
                raise Conflict("FILE_STALE", "仓库刚有新的提交，请按最新的内容重做") from exc
            raise

    async def members(self, app: str, key: str) -> list[RepoMember]:
        row = await self._row(app, key)
        instance = await self._instance(row)
        host = await self._factory.files(instance)
        found = await host.members(_ref(row), effective=False)
        known = await self.accounts.by_remotes(row.instance_uuid, [m.user_id for m in found])
        return [
            RepoMember(
                uid=known[m.user_id].subject_uid if m.user_id in known else None,
                username=m.username,
                level=level_of(instance.host_kind, m.role),
                role=m.role,
            )
            for m in found
        ]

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
            raise NotSupported("企业自己接入的代码仓库没有「全体成员」团队，要逐个加人")
        host = await self._factory.platform(instance)
        await host.share_with_team(instance.everyone_team, row.path, on)

    async def _home(self) -> tuple[Instance, str]:
        instance = await self.instances.provided()
        if instance is None or not instance.org or not instance.everyone_team:
            raise Conflict(
                "PLATFORM_GIT_PREPARING", "平台的 Git 服务还在给你们企业准备，请过几分钟再试"
            )
        return instance, instance.org

    async def _row(self, app: str, key: str) -> ManagedRepo:
        row = (await self.rows.of_app(app, [key])).get(key)
        if row is None or row.remote_id is None:
            raise NotFound("REPO_NOT_FOUND", "没有登记过这个仓库")
        return row

    async def _instance(self, row: ManagedRepo) -> Instance:
        instance = await self.instances.reachable(row.instance_uuid)
        if instance is None:
            raise NotFound("INSTANCE_NOT_FOUND", "仓库所在的实例已经断开")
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
        files = await host.tree(row.path, commit, limit=self._max_files)
        if files is None:
            raise Invalid(
                "REPO_TOO_LARGE",
                f"仓库里的文件超过 {self._max_files} 个，读不了目录",
                limit=self._max_files,
            )
        return files


def _remote(row: ManagedRepo) -> str:
    if row.remote_id is None:
        raise NotFound("REPO_NOT_FOUND", "没有登记过这个仓库")
    return row.remote_id


def _ref(row: ManagedRepo) -> ProjectRef:
    return ProjectRef(ProjectKind.PROJECT, _remote(row))


async def _removed(host: FileHost, ref: ProjectRef, user_id: str) -> None:
    if await host.member(ref, user_id, effective=False) is not None:
        await host.remove_member(ref, user_id)
