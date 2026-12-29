from __future__ import annotations

from contextlib import AsyncExitStack
from datetime import datetime
from typing import Annotated
from uuid import UUID

from atlas_servicekit import Said
from atlas_ucclient import Level, LevelName
from fastapi import APIRouter, Path, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import Base64Bytes, BaseModel, Field
from starlette.types import Receive, Scope, Send

from ..errors import CodeRepoError
from ..instances import HostAuthor, HostKind, HostRepo, HostStream, Instance, PushRule
from ..repos import (
    AdoptionPlan,
    Change,
    ChangeKind,
    ManagedRepo,
    MemberOutcome,
    RepoChoice,
    RepoMember,
    Revision,
    Write,
)
from .deps import CodeRepoDep, RepoCallerDep, SessionDep

__all__ = ["router"]

router = APIRouter(prefix="/internal/v1/repos", tags=["repos"])

type Key = Annotated[str, Field(min_length=1, max_length=64)]
type CommitId = Annotated[str, Query(min_length=7, max_length=64, pattern=r"^[0-9a-f]+$")]
type FilePath = Annotated[str, Field(min_length=1, max_length=1000)]


class CreateRepoIn(BaseModel):
    key: Key
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)


class RepoOut(BaseModel):
    key: str
    instance_id: UUID
    kind: HostKind
    provided: bool
    path: str
    default_branch: str
    web_url: str
    clone_url: str
    ssh_url: str
    empty: bool
    archived: bool
    open_to_all: bool
    rules_url: str

    @classmethod
    def of(cls, key: str, repo: HostRepo, instance: Instance) -> RepoOut:
        return cls(
            key=key,
            instance_id=instance.instance_uuid,
            kind=instance.host_kind,
            provided=instance.provided,
            path=repo.path,
            default_branch=repo.default_branch,
            web_url=repo.web_url,
            clone_url=repo.clone_url,
            ssh_url=repo.ssh_url,
            empty=repo.empty,
            archived=repo.archived,
            open_to_all=repo.open_to_all,
            rules_url=repo.rules_url,
        )


class ChoiceOut(BaseModel):
    instance_id: UUID
    instance_name: str
    remote_id: str
    path: str
    name: str
    description: str
    open_to_all: bool
    used_by_key: str | None

    @classmethod
    def of(cls, c: RepoChoice, app: str) -> ChoiceOut:
        return cls(
            instance_id=c.instance.instance_uuid,
            instance_name=c.instance.title,
            remote_id=c.project.ref.id,
            path=c.project.path,
            name=c.project.name,
            description=c.project.description,
            open_to_all=c.project.open_to_all,
            used_by_key=_used(c.used_by, app),
        )


class ChoicesOut(BaseModel):
    items: list[ChoiceOut]
    has_more: bool
    notices: list[Said]


class RepoMemberOut(BaseModel):
    uid: str | None
    username: str
    level: LevelName
    role: str
    inherited: bool

    @classmethod
    def of(cls, m: RepoMember) -> RepoMemberOut:
        return cls(
            uid=m.uid, username=m.username, level=m.level.code, role=m.role, inherited=m.inherited
        )


class PlanOut(BaseModel):
    path: str
    name: str
    open_to_all: bool
    push_rule: PushRule
    too_many_files: bool
    used_by_key: str | None
    members: list[RepoMemberOut]

    @classmethod
    def of(cls, plan: AdoptionPlan, app: str) -> PlanOut:
        return cls(
            path=plan.repo.path,
            name=plan.repo.name,
            open_to_all=plan.repo.open_to_all,
            push_rule=plan.push_rule,
            too_many_files=plan.too_many_files,
            used_by_key=_used(plan.used_by, app),
            members=[RepoMemberOut.of(m) for m in plan.members],
        )


class AdoptIn(BaseModel):
    key: Key
    uid: UUID
    instance_id: UUID
    remote_id: str = Field(min_length=1, max_length=64)


class HeadsIn(BaseModel):
    keys: list[Key] = Field(min_length=1, max_length=100)


class HeadOut(BaseModel):
    key: str
    commit: str | None
    error: Said | None


class FileOut(BaseModel):
    path: str
    blob_id: str
    size: int


class ChangeOut(BaseModel):
    kind: ChangeKind
    path: str
    blob_id: str | None
    old_path: str | None
    old_blob_id: str | None

    @classmethod
    def of(cls, c: Change) -> ChangeOut:
        return cls(
            kind=c.kind,
            path=c.path,
            blob_id=c.blob_id,
            old_path=c.old_path,
            old_blob_id=c.old_blob_id,
        )


class AuthorIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=3, max_length=200)


class WriteIn(BaseModel):
    path: FilePath
    content: Base64Bytes | None = Field(default=None, repr=False)
    expected: str | None = Field(default=None, max_length=64)
    from_path: FilePath | None = None


class CommitIn(BaseModel):
    request_id: UUID
    author: AuthorIn
    message: str = Field(min_length=1, max_length=2000)
    writes: list[WriteIn] = Field(min_length=1, max_length=200)


class CommitDoneOut(BaseModel):
    commit: str


class CommitOut(BaseModel):
    commit: str
    parents: list[str]
    author_name: str
    author_email: str
    at: datetime
    message: str
    request_id: str | None

    @classmethod
    def of(cls, r: Revision) -> CommitOut:
        return cls(
            commit=r.commit.id,
            parents=r.commit.parents,
            author_name=r.commit.author.name,
            author_email=r.commit.author.email,
            at=r.commit.at,
            message=r.message,
            request_id=r.request_id,
        )


class HistoryOut(BaseModel):
    items: list[CommitOut]
    has_more: bool


class SetMemberIn(BaseModel):
    uid: UUID
    level: LevelName


class SetMembersIn(BaseModel):
    members: list[SetMemberIn] = Field(min_length=1, max_length=50)


class SetMemberOut(BaseModel):
    uid: str
    outcome: MemberOutcome
    reason: Said | None


class PushRuleOut(BaseModel):
    push_rule: PushRule


class ShareIn(BaseModel):
    on: bool


def _used(row: ManagedRepo | None, app: str) -> str | None:
    if row is None:
        return None
    return row.app_key if row.app == app else ""


class HeldStream(StreamingResponse):
    def __init__(self, held: AsyncExitStack[bool | None], stream: HostStream) -> None:
        super().__init__(
            stream.chunks,
            media_type="application/octet-stream",
            headers={"Content-Length": str(stream.size)} if stream.size is not None else None,
        )
        self._held = held

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._held.aclose()


@router.post("", response_model=RepoOut, status_code=201)
async def create_repo(
    body: CreateRepoIn, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> RepoOut:
    """在平台提供的 Git 服务上新建仓库，登记成由调用方管。

    key 由调用方定，之后都用它指这个仓库。同一个 key 再调一次，返回同一个仓库。
    重名的自动加数字后缀。
    """
    repos = cr.repos(session)
    await repos.create(app, body.key, body.name, body.description)
    return RepoOut.of(body.key, *await repos.get(app, body.key))


@router.get("/choices", response_model=ChoicesOut)
async def choices(
    uid: UUID,
    app: RepoCallerDep,
    cr: CodeRepoDep,
    session: SessionDep,
    q: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1)] = 1,
) -> ChoicesOut:
    """企业自己接入的代码仓库里，这个人是 Owner 的仓库，看的是仓库里现在的角色。

    used_by_key 是占用它的登记：自己登记的给 key，别的系统登记的给空字符串，没被占用是 null。
    notices 是哪些实例没列出来、为什么。
    """
    found = await cr.adoption(session).choices(str(uid), q.strip() or None, page)
    return ChoicesOut(
        items=[ChoiceOut.of(c, app) for c in found.items],
        has_more=found.more,
        notices=found.notices,
    )


@router.get("/plan", response_model=PlanOut)
async def adoption_plan(
    uid: UUID,
    instance_id: UUID,
    remote_id: Annotated[str, Query(min_length=1, max_length=64)],
    app: RepoCallerDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> PlanOut:
    """登记一个已有的仓库之前看一眼：现在有哪些成员、默认分支能不能直接推送、文件是不是太多。

    成员带上从上级群组来的，uid 为空的是对不上平台成员的账号。这个人不是 Owner 时回 403。
    """
    found = await cr.adoption(session).plan(str(uid), instance_id, remote_id)
    return PlanOut.of(found, app)


@router.post("/adopt", response_model=RepoOut, status_code=201)
async def adopt_repo(
    body: AdoptIn, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> RepoOut:
    """登记一个已有的仓库，之后和新建的一样用。不改仓库里的任何东西。

    同一个 key 和仓库再调一次，返回同一条登记；仓库已经被占用回 409 REPO_USED。
    """
    await cr.adoption(session).adopt(app, body.key, str(body.uid), body.instance_id, body.remote_id)
    return RepoOut.of(body.key, *await cr.repos(session).get(app, body.key))


@router.post("/heads", response_model=list[HeadOut])
async def heads(
    body: HeadsIn, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> list[HeadOut]:
    """一次问多个仓库默认分支的最新提交。

    commit 为空、error 也为空，是还没有任何提交；error 是问不到的原因（错误码），不影响别的仓库。
    """
    found = await cr.repos(session).heads(app, list(dict.fromkeys(body.keys)))
    return [HeadOut(key=h.key, commit=h.commit, error=h.error) for h in found]


@router.get("/{key}", response_model=RepoOut)
async def get_repo(key: str, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep) -> RepoOut:
    """仓库的路径和拉取地址。"""
    return RepoOut.of(key, *await cr.repos(session).get(app, key))


@router.get("/{key}/push-rule", response_model=PushRuleOut)
async def push_rule(
    key: str, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> PushRuleOut:
    """默认分支能不能直接推送：write 有读写权限就行，owner 要 Owner，blocked 谁都不行。"""
    return PushRuleOut(push_rule=await cr.repos(session).push_rule(app, key))


@router.put("/{key}/accounts/{uid}", response_model=SetMemberOut)
async def open_account(
    key: str, uid: UUID, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> SetMemberOut:
    """这个人第一次要拉取时调：他在仓库所在的实例上还没有账号，就建一个。

    没建成时 reason 说明原因，例如邮箱已经被另一个账号用了，要找管理员关联。
    平台提供的实例上，账号随用户开通，这里不建。
    """
    instance = await cr.repos(session).instance_of(app, key)
    accounts = cr.accounts(session)
    try:
        if instance.provided:
            there = await accounts.account_of(instance.instance_uuid, str(uid))
            outcome = MemberOutcome.DONE if there is not None else MemberOutcome.NO_ACCOUNT
            return SetMemberOut(uid=str(uid), outcome=outcome, reason=None)
        await accounts.ensure(instance, str(uid), str(uid))
    except CodeRepoError as exc:
        return SetMemberOut(uid=str(uid), outcome=MemberOutcome.FAILED, reason=exc.message)
    return SetMemberOut(uid=str(uid), outcome=MemberOutcome.DONE, reason=None)


@router.delete("/{key}/unlinked/{username}", status_code=204)
async def drop_unlinked(
    key: str, username: str, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> Response:
    """把一个对不上平台成员的账号从仓库里移除。从上级群组来的移除不了，回 409。"""
    await cr.repos(session).drop_unlinked(app, key, username)
    return Response(status_code=204)


@router.delete("/{key}", status_code=204)
async def forget_repo(
    key: str, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> Response:
    """不再管这个仓库。只删登记，仓库和里面的文件不动。"""
    await cr.repos(session).forget(app, key)
    return Response(status_code=204)


@router.get("/{key}/tree", response_model=list[FileOut])
async def tree(
    key: str, commit: CommitId, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> list[FileOut]:
    """某次提交里的全部文件。用 Git LFS 存的，给真正那一份的内容编号和大小。"""
    files = await cr.repos(session).tree(app, key, commit)
    return [FileOut(path=f.path, blob_id=f.blob_id, size=f.size) for f in files]


@router.get("/{key}/file", response_class=StreamingResponse)
async def file(
    key: str,
    commit: CommitId,
    path: Annotated[str, Query(min_length=1, max_length=1000)],
    app: RepoCallerDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> StreamingResponse:
    """某次提交里一个文件的原文，按字节流给。"""
    held = AsyncExitStack()
    stream = await held.enter_async_context(cr.repos(session).open(app, key, commit, path))
    return HeldStream(held, stream)


@router.get("/{key}/changes", response_model=list[ChangeOut])
async def changes(
    key: str,
    old: CommitId,
    new: CommitId,
    app: RepoCallerDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> list[ChangeOut]:
    """两次提交之间变了哪些文件。内容没变、只换了位置的算改名。"""
    return [ChangeOut.of(c) for c in await cr.repos(session).changes(app, key, old, new)]


@router.get("/{key}/commits", response_model=HistoryOut)
async def history(
    key: str,
    start: CommitId,
    app: RepoCallerDep,
    cr: CodeRepoDep,
    session: SessionDep,
    path: Annotated[str | None, Query(max_length=1000)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> HistoryOut:
    """从 start 往前的提交，新的在前，一页 50 条；给了 path 就只要改过这个文件的。

    翻页时 start 不变，中间有人提交也不会错位。
    """
    found = await cr.repos(session).history(app, key, start, file=path or None, page=page)
    return HistoryOut(items=[CommitOut.of(r) for r in found.items], has_more=found.more)


@router.post("/{key}/commits", response_model=CommitDoneOut, status_code=201)
async def commit(
    key: str, body: CommitIn, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> CommitDoneOut:
    """把一组改动提交到默认分支，全部成功或全部不做。

    expected 是操作的人看到的那一份的内容编号，新文件不填；对不上回 409 FILE_STALE。
    content 不填：有 from_path 是改名，没有是删除。同一个 request_id 再调一次，返回同一次提交。
    """
    done = await cr.repos(session).commit(
        app,
        key,
        request_id=str(body.request_id),
        author=HostAuthor(body.author.name, body.author.email),
        message=body.message,
        writes=[Write(w.path, w.content, w.expected, w.from_path) for w in body.writes],
    )
    return CommitDoneOut(commit=done)


@router.put("/{key}/large-files/{sha256}", status_code=204)
async def store_large(
    key: str,
    sha256: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
    size: Annotated[int, Query(gt=0)],
    request: Request,
    app: RepoCallerDep,
    cr: CodeRepoDep,
    session: SessionDep,
) -> Response:
    """存一个大文件（Git LFS），请求体就是文件内容，边收边转。

    只是存下来，要让它出现在仓库里，还要提交指向它的指针文件。已经存过的直接返回。
    """
    await cr.repos(session).store_large(app, key, sha256, size, request.stream())
    return Response(status_code=204)


@router.get("/{key}/members", response_model=list[RepoMemberOut])
async def members(
    key: str, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep, inherited: bool = False
) -> list[RepoMemberOut]:
    """仓库现在的直接成员；inherited 时也带上从上级群组来的。uid 为空的是对不上平台成员的账号。"""
    found = await cr.repos(session).members(app, key, inherited=inherited)
    return [RepoMemberOut.of(m) for m in found]


@router.put("/{key}/members", response_model=list[SetMemberOut])
async def set_members(
    key: str, body: SetMembersIn, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> list[SetMemberOut]:
    """按名单设成员的级别，NONE 是移除；没列出来的人不动。各人的结果分开给。"""
    wanted = {str(m.uid): Level.of(m.level) for m in body.members}
    done = await cr.repos(session).set_members(app, key, wanted)
    return [SetMemberOut(uid=r.uid, outcome=r.outcome, reason=r.reason) for r in done]


@router.put("/{key}/everyone", status_code=204)
async def share(
    key: str, body: ShareIn, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> Response:
    """给不给「全体成员」只读。企业自己接入的代码仓库没有这个团队，回 409 NOT_SUPPORTED。"""
    await cr.repos(session).share(app, key, body.on)
    return Response(status_code=204)
