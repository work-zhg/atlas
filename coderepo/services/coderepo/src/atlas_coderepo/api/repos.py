from __future__ import annotations

from contextlib import AsyncExitStack
from datetime import datetime
from typing import Annotated
from uuid import UUID

from atlas_ucclient import Level, LevelName
from fastapi import APIRouter, Query, Response
from fastapi.responses import StreamingResponse
from pydantic import Base64Bytes, BaseModel, Field
from starlette.types import Receive, Scope, Send

from ..instances import HostAuthor, HostKind, HostRepo, HostStream, Instance
from ..repos import Change, ChangeKind, MemberOutcome, Revision, Write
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
        )


class HeadsIn(BaseModel):
    keys: list[Key] = Field(min_length=1, max_length=100)


class HeadOut(BaseModel):
    key: str
    commit: str | None
    error: str | None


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


class RepoMemberOut(BaseModel):
    uid: str | None
    username: str
    level: LevelName
    role: str


class SetMemberIn(BaseModel):
    uid: UUID
    level: LevelName


class SetMembersIn(BaseModel):
    members: list[SetMemberIn] = Field(min_length=1, max_length=50)


class SetMemberOut(BaseModel):
    uid: str
    outcome: MemberOutcome
    reason: str | None


class ShareIn(BaseModel):
    on: bool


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


@router.get("/{key}/members", response_model=list[RepoMemberOut])
async def members(
    key: str, app: RepoCallerDep, cr: CodeRepoDep, session: SessionDep
) -> list[RepoMemberOut]:
    """仓库现在的直接成员。uid 为空的是对不上平台成员的账号。"""
    return [
        RepoMemberOut(uid=m.uid, username=m.username, level=m.level.code, role=m.role)
        for m in await cr.repos(session).members(app, key)
    ]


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
