from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator, Callable, Collection, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import IO, Any
from uuid import UUID, uuid4

from atlas_tenancy import TenantScope
from atlas_ucclient import Level
from atlas_wiki.access import PushRule
from atlas_wiki.changes.large import pointer
from atlas_wiki.content import StoredFile
from atlas_wiki.repo import (
    Author,
    Change,
    ChangeKind,
    Commit,
    CommitRequest,
    FileStream,
    HeadResult,
    Log,
    RepoChoice,
    RepoChoices,
    RepoFault,
    RepoInfo,
    RepoMember,
    RepoPlan,
    RepoRef,
    SetResult,
    TreeEntry,
    repo_error,
)
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

TENANT = UUID("00000000-0000-0000-0000-0000000e0001")
OTHER_TENANT = UUID("00000000-0000-0000-0000-0000000e0002")
DATA_CODE = "WikiProject"
CREATE = "project:create"
START = datetime(2026, 12, 28, 10, 0, tzinfo=UTC)
PAGE = 3
INSTANCE = UUID("00000000-0000-7000-8000-00000000c0de")


@dataclass
class Person:
    uid: str
    name: str
    account: str
    tenant: UUID = TENANT
    kind: str = "human"
    status: str = "active"
    can_access: bool = True
    can_create: bool = True
    dept: str | None = None
    locale: str = "zh-CN"


@dataclass
class Given:
    id: str
    data_id: str
    type: str
    subject: str
    level: str


@dataclass
class FakeUserCenter:
    people: dict[str, Person] = field(default_factory=dict)
    depts: dict[str, tuple[str, UUID]] = field(default_factory=dict)
    objects: dict[str, tuple[str, UUID]] = field(default_factory=dict)
    grants: list[Given] = field(default_factory=list)
    everything: dict[str, str] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)
    down: bool = False

    def add(self, name: str, account: str, **kw: Any) -> Person:
        uid = kw.pop("uid", None) or str(uuid4())
        person = Person(uid, name, account, **kw)
        self.people[uid] = person
        return person

    def dept(self, name: str, tenant: UUID = TENANT) -> str:
        uid = str(uuid4())
        self.depts[uid] = (name, tenant)
        return uid

    def give(self, project: str, level: str, person: Person | str) -> str:
        kind, subject = ("DEPT", person) if isinstance(person, str) else ("USER", person.uid)
        self.grants = [g for g in self.grants if (g.data_id, g.subject) != (project, subject)] + [
            Given(str(uuid4()), project, kind, subject, level)
        ]
        return self.grants[-1].id

    def level(self, project: str, person: Person) -> Level:
        if person.status != "active" or self.objects.get(project, ("", None))[1] != person.tenant:
            return Level.NONE
        found = [Level.of(self.everything.get(person.uid))]
        found += [
            Level.of(g.level)
            for g in self.grants
            if g.data_id == project and g.subject in (person.uid, person.dept)
        ]
        return max(found)

    def app(self) -> FastAPI:
        api = FastAPI()
        uc = self

        @api.middleware("http")
        async def _record(request: Request, call_next: Any) -> Any:
            uc.calls.append((request.method, request.url.path))
            if uc.down:
                return JSONResponse({"message": "down"}, status_code=503)
            return await call_next(request)

        def mine(request: Request) -> list[Person]:
            tenant = UUID(request.headers["x-tenant-id"])
            return [p for p in uc.people.values() if p.tenant == tenant]

        def info(p: Person) -> dict[str, Any]:
            return {
                "id": p.uid,
                "user_type": p.kind,
                "account": p.account,
                "name": p.name,
                "email": None,
                "status": p.status,
                "dept_id": p.dept,
                "owner_id": None,
                "locale": p.locale,
                "timezone": "Asia/Shanghai",
            }

        def refused(code: str, status: int = 409) -> JSONResponse:
            return JSONResponse({"code": code, "message": code}, status_code=status)

        def one_owner_left(data_id: str, without: str) -> bool:
            return any(
                g.level == "OWNER" and g.id != without for g in uc.grants if g.data_id == data_id
            )

        @api.get("/open/v1/users/{uid}/authz")
        async def authz(uid: str) -> Any:
            p = uc.people.get(uid)
            if p is None:
                return JSONResponse({"message": "no user"}, status_code=404)
            user = {**info(p), "tenant_id": str(p.tenant)}
            return {
                "user": user,
                "can_access": p.can_access,
                "roles": [],
                "permissions": [CREATE] if p.can_create else [],
            }

        @api.post("/open/v1/users/batch")
        async def users(request: Request) -> Any:
            ids = (await request.json())["ids"]
            return [info(p) for p in mine(request) if p.uid in ids]

        @api.get("/open/v1/users")
        async def search_users(request: Request, q: str = "") -> Any:
            items = [info(p) for p in mine(request) if q in p.name or q in p.account]
            return {"items": items, "total": len(items)}

        @api.get("/open/v1/depts/tree")
        async def depts(request: Request) -> Any:
            tenant = UUID(request.headers["x-tenant-id"])
            return [
                {"id": uid, "parent_id": None, "name": name, "leader_id": None}
                for uid, (name, t) in uc.depts.items()
                if t == tenant
            ]

        @api.post("/open/v1/data-permissions/check/batch")
        async def check(request: Request) -> Any:
            body = await request.json()
            assert body["data_code"] == DATA_CODE
            person = uc.people[body["user_id"]]
            return {"levels": {i: uc.level(i, person).code for i in body["data_ids"]}}

        @api.post("/open/v1/data-permissions/accessible/batch")
        async def accessible(request: Request) -> Any:
            body = await request.json()
            assert body["data_codes"] == [DATA_CODE]
            out = {}
            for uid in body["user_ids"]:
                p = uc.people[uid]
                direct = {
                    g.data_id: uc.level(g.data_id, p).code
                    for g in uc.grants
                    if g.subject in (p.uid, p.dept) and uc.level(g.data_id, p) > Level.NONE
                }
                out[uid] = {
                    DATA_CODE: {
                        "items": direct,
                        "type_permission": uc.everything.get(uid, "NONE"),
                    }
                }
            return {"users": out}

        @api.post("/open/v1/data-permissions/acl/batch")
        async def acl(request: Request) -> Any:
            ids = (await request.json())["data_ids"]

            def subject(g: Given) -> dict[str, Any]:
                if g.type == "DEPT":
                    return {"type": "DEPT", "id": g.subject, "name": uc.depts[g.subject][0]}
                p = uc.people[g.subject]
                return {
                    "type": "USER",
                    "id": p.uid,
                    "name": p.name,
                    "account": p.account,
                    "status": p.status,
                    "user_type": p.kind,
                }

            return {
                "items": {
                    i: [
                        {
                            "id": g.id,
                            "permission": g.level,
                            "subject": subject(g),
                            "include_sub": g.type == "DEPT",
                            "source": "api",
                            "granted_at": START.isoformat(),
                        }
                        for g in uc.grants
                        if g.data_id == i
                    ]
                    for i in ids
                }
            }

        @api.post("/open/v1/data-permissions/rosters/batch")
        async def rosters(request: Request) -> Any:
            return {
                "rosters": {
                    i: {
                        p.uid: uc.level(i, p).code
                        for p in mine(request)
                        if uc.level(i, p) > Level.NONE
                    }
                    for i in (await request.json())["data_ids"]
                    if i in uc.objects
                }
            }

        @api.post("/open/v1/data-permissions/objects/batch", status_code=201)
        async def write(request: Request) -> Any:
            body = await request.json()
            tenant = UUID(request.headers["x-tenant-id"])
            for obj in body["objects"]:
                uc.objects.setdefault(obj["data_id"], (obj["data_name"] or "", tenant))
                for g in obj["grants"]:
                    who = g["subject_id"]
                    uc.give(obj["data_id"], g["permission"], uc.people.get(who, who))
            return {"ok": True}

        @api.patch("/open/v1/data-permissions/acl/{acl_id}")
        async def change(acl_id: str, request: Request) -> Any:
            level = (await request.json())["permission"]
            [g] = [g for g in uc.grants if g.id == acl_id]
            if g.level == "OWNER" and level != "OWNER" and not one_owner_left(g.data_id, g.id):
                return refused("LAST_DATA_OWNER")
            g.level = level
            return {"ok": True}

        @api.delete("/open/v1/data-permissions/acl/{acl_id}")
        async def revoke(acl_id: str) -> Any:
            [g] = [g for g in uc.grants if g.id == acl_id]
            if g.level == "OWNER" and not one_owner_left(g.data_id, g.id):
                return refused("LAST_DATA_OWNER")
            uc.grants.remove(g)
            return {"ok": True}

        @api.patch("/open/v1/data-objects")
        async def rename(request: Request) -> Any:
            body = await request.json()
            uc.objects[body["data_id"]] = (body["data_name"], uc.objects[body["data_id"]][1])
            return {"ok": True}

        @api.post("/open/v1/data-permissions/objects/delete")
        async def drop(request: Request) -> Any:
            for i in (await request.json())["data_ids"]:
                uc.objects.pop(i, None)
                uc.grants = [g for g in uc.grants if g.data_id != i]
            return {"deleted_acls": 1}

        return api


def blob(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


@dataclass
class FakeRepo:
    tenant: UUID
    name: str
    commits: list[tuple[Commit, dict[str, bytes]]] = field(default_factory=list)
    members: dict[UUID, Level] = field(default_factory=dict)
    everyone: bool = False
    gone: bool = False
    remote_id: str | None = None
    from_group: dict[UUID, Level] = field(default_factory=dict)
    unlinked: dict[str, str] = field(default_factory=dict)
    open_to_all: bool = False
    push_rule: PushRule = PushRule.WRITE


@dataclass
class FakeHost:
    repos: dict[UUID, FakeRepo] = field(default_factory=dict)
    company: dict[str, FakeRepo] = field(default_factory=dict)
    accounts: set[UUID] = field(default_factory=set)
    refuse_accounts: set[UUID] = field(default_factory=set)
    staff: set[UUID] = field(default_factory=set)
    sets: int = 0
    large: dict[str, bytes] = field(default_factory=dict)
    reads: list[str] = field(default_factory=list)
    refuse_members: set[UUID] = field(default_factory=set)
    down: bool = False
    meanwhile: list[Callable[[], object]] = field(default_factory=list)
    ticks: int = 0

    def _repo(self, project: UUID) -> FakeRepo:
        if self.down:
            raise repo_error(RepoFault.UNREACHABLE)
        repo = self.repos.get(project)
        if repo is None or repo.gone or repo.tenant != TenantScope.require():
            raise repo_error(RepoFault.MISSING)
        return repo

    def _files(self, project: UUID, commit: str) -> dict[str, bytes]:
        for c, files in self._repo(project).commits:
            if c.commit_id == commit:
                return files
        raise repo_error(RepoFault.NOT_FOUND)

    def _entry(self, path: str, data: bytes) -> TreeEntry:
        for sha, real in self.large.items():
            if data == pointer(sha, len(real)):
                return TreeEntry(path, sha, len(real))
        return TreeEntry(path, blob(data), len(data))

    def push(
        self,
        project: UUID,
        files: dict[str, bytes | None],
        message: str = "本机改的",
        author: str = "赵工",
        request_id: str | None = None,
    ) -> str:
        repo = self.repos[project]
        now = dict(repo.commits[-1][1]) if repo.commits else {}
        for path, data in files.items():
            if data is None:
                now.pop(path)
            else:
                now[path] = data
        self.ticks += 1
        commit = Commit(
            blob(f"{project}{self.ticks}".encode()),
            [repo.commits[-1][0].commit_id] if repo.commits else [],
            Author(author, f"{author}@example.test"),
            START + timedelta(minutes=self.ticks),
            message,
            request_id,
        )
        repo.commits.append((commit, now))
        return commit.commit_id

    def files(self, project: UUID) -> dict[str, bytes]:
        return self.repos[project].commits[-1][1]

    async def create(self, project: UUID, name: str, description: str) -> RepoInfo:
        if self.down:
            raise repo_error(RepoFault.UNREACHABLE)
        self.repos.setdefault(project, FakeRepo(TenantScope.require(), name))
        return await self.info(project)

    async def info(self, project: UUID) -> RepoInfo:
        path = f"xinghe/{self._repo(project).name}"
        web = f"https://git.example.test/{path}"
        return RepoInfo(
            path,
            "main",
            f"{web}.git",
            f"git@git.example.test:{path}.git",
            web,
            self._repo(project).open_to_all,
            f"{web}/settings/branches",
        )

    def company_repo(self, name: str, owner: UUID, files: dict[str, bytes], **kw: Any) -> FakeRepo:
        remote_id = str(len(self.company) + 1)
        repo = FakeRepo(TENANT, name, remote_id=remote_id, **kw)
        repo.members[owner] = Level.OWNER
        self.company[remote_id] = repo
        self.accounts |= {*repo.members, *repo.from_group}
        draft = UUID(int=int(remote_id))
        self.repos[draft] = repo
        self.push(draft, files)
        del self.repos[draft]
        return repo

    def _used(self, repo: FakeRepo) -> UUID | None:
        return next((p for p, r in self.repos.items() if r is repo), None)

    async def choices(self, uid: str, q: str, page: int) -> RepoChoices:
        mine = [
            r
            for r in self.company.values()
            if r.members.get(UUID(uid)) is Level.OWNER and q in r.name
        ]
        return RepoChoices(
            [
                RepoChoice(
                    RepoRef(INSTANCE, str(r.remote_id)),
                    "公司 Gitea",
                    f"backend/{r.name}",
                    r.name,
                    "",
                    r.open_to_all,
                    self._used(r) is not None,
                    self._used(r),
                )
                for r in mine[(page - 1) * PAGE : page * PAGE]
            ],
            len(mine) > page * PAGE,
            ["「公司 GitHub」是 GitHub，暂不支持选用上面的仓库"],
        )

    async def plan(self, uid: str, ref: RepoRef) -> RepoPlan:
        repo = self.company.get(ref.remote_id)
        if repo is None or repo.members.get(UUID(uid)) is not Level.OWNER:
            raise repo_error(RepoFault.NOT_OWNER)
        return RepoPlan(
            f"backend/{repo.name}",
            repo.name,
            repo.open_to_all,
            repo.push_rule,
            False,
            self._used(repo) is not None,
            self._everyone_in(repo),
        )

    async def adopt(self, project: UUID, uid: str, ref: RepoRef) -> RepoInfo:
        if self.down:
            raise repo_error(RepoFault.UNREACHABLE)
        repo = self.company[ref.remote_id]
        if self._used(repo) not in (None, project):
            raise repo_error(RepoFault.USED)
        self.repos[project] = repo
        return await self.info(project)

    async def push_rule(self, project: UUID) -> PushRule:
        return self._repo(project).push_rule

    async def forget(self, project: UUID) -> None:
        self.repos.pop(project, None)

    async def heads(self, projects: Collection[UUID]) -> dict[UUID, HeadResult]:
        if self.down:
            raise repo_error(RepoFault.UNREACHABLE)
        out = {}
        for p in projects:
            repo = self.repos.get(p)
            if repo is None or repo.gone or repo.tenant != TenantScope.require():
                out[p] = HeadResult(None, RepoFault.MISSING)
            else:
                out[p] = HeadResult(repo.commits[-1][0].commit_id if repo.commits else None)
        return out

    async def tree(self, project: UUID, commit: str) -> list[TreeEntry]:
        self.reads.append(f"tree {commit[:7]}")
        return [self._entry(p, data) for p, data in sorted(self._files(project, commit).items())]

    @asynccontextmanager
    async def read(self, project: UUID, commit: str, path: str) -> AsyncIterator[FileStream]:
        self.reads.append(path)
        data = self._files(project, commit).get(path)
        if data is None:
            raise repo_error(RepoFault.NOT_FOUND)
        real = self.large.get(self._entry(path, data).blob_id, data)

        async def chunks() -> AsyncIterator[bytes]:
            for i in range(0, len(real), 1000):
                yield real[i : i + 1000]

        yield FileStream(len(real), chunks())

    async def changes(self, project: UUID, old: str, new: str) -> list[Change]:
        before = {p: self._entry(p, d).blob_id for p, d in self._files(project, old).items()}
        after = {p: self._entry(p, d).blob_id for p, d in self._files(project, new).items()}
        gone = {b: p for p, b in before.items() if p not in after}
        out = []
        for path, b in after.items():
            if path in before:
                if before[path] != b:
                    out.append(Change(ChangeKind.MODIFIED, path, b, path, before[path]))
            elif b in gone:
                out.append(Change(ChangeKind.RENAMED, path, b, gone.pop(b), b))
            else:
                out.append(Change(ChangeKind.ADDED, path, b))
        out += [Change(ChangeKind.DELETED, p, None, p, b) for b, p in gone.items()]
        return sorted(out, key=lambda c: c.path)

    async def log(
        self, project: UUID, start: str, *, path: str | None = None, page: int = 1
    ) -> Log:
        commits = self._repo(project).commits
        at = next((i for i, (c, _) in enumerate(commits) if c.commit_id == start), None)
        if at is None:
            raise repo_error(RepoFault.NOT_FOUND)
        found = []
        for i in range(at, -1, -1):
            before = commits[i - 1][1] if i else {}
            if path is None or before.get(path) != commits[i][1].get(path):
                found.append(commits[i][0])
        return Log(found[(page - 1) * PAGE : page * PAGE], len(found) > page * PAGE)

    async def store_large(
        self, project: UUID, sha256: str, size: int, chunks: AsyncIterator[bytes]
    ) -> None:
        self._repo(project)
        data = b"".join([c async for c in chunks])
        assert (hashlib.sha256(data).hexdigest(), len(data)) == (sha256, size)
        self.large[sha256] = data

    async def commit(self, project: UUID, request: CommitRequest) -> str:
        repo = self._repo(project)
        for c, _ in repo.commits:
            if c.request_id == str(request.request_id):
                return c.commit_id
        now = dict(repo.commits[-1][1]) if repo.commits else {}
        after = dict(now)
        for w in request.writes:
            source = w.from_path or w.path
            have = self._entry(source, now[source]).blob_id if source in now else None
            if have != w.expected or (source != w.path and w.path in now):
                raise repo_error(RepoFault.STALE)
            if w.from_path:
                after[w.path] = after.pop(source) if w.content is None else w.content
                after.pop(source, None)
            elif w.content is None:
                del after[w.path]
            else:
                after[w.path] = w.content
        seen = len(repo.commits)
        await asyncio.sleep(0.001)
        if self.meanwhile:
            self.meanwhile.pop(0)()
        if len(repo.commits) != seen:
            raise repo_error(RepoFault.STALE)
        changed = {p: after.get(p) for p in {*now, *after} if now.get(p) != after.get(p)}
        return self.push(
            project, changed, request.message, request.author.name, str(request.request_id)
        )

    def _everyone_in(self, repo: FakeRepo) -> list[RepoMember]:
        group = dict.fromkeys(self.staff if repo.everyone else (), Level.READ) | repo.from_group
        both = {
            u: max(repo.members.get(u, Level.NONE), group.get(u, Level.NONE))
            for u in {**repo.members, **group}
        }
        platform = RepoMember(None, "gitea-admin", Level.OWNER, "owner", True)
        return [
            RepoMember(u, str(u)[-4:], level, level.code, repo.members.get(u) != level)
            for u, level in both.items()
        ] + [
            *([platform] if repo.remote_id is None else []),
            *(RepoMember(None, name, Level.WRITE, role) for name, role in repo.unlinked.items()),
        ]

    async def members(self, project: UUID, *, inherited: bool = False) -> list[RepoMember]:
        repo = self._repo(project)
        return [m for m in self._everyone_in(repo) if inherited or not m.inherited]

    async def set_members(self, project: UUID, wanted: Mapping[UUID, Level]) -> list[SetResult]:
        repo = self._repo(project)
        self.sets += 1
        out = []
        for uid, level in wanted.items():
            if repo.remote_id is not None and uid not in self.accounts:
                out.append(SetResult(uid, level is Level.NONE, None, level is not Level.NONE))
                continue
            if uid in self.refuse_members:
                out.append(SetResult(uid, False, "还没有 Git 账号，开通后自动同步"))
                continue
            if level is Level.NONE:
                repo.members.pop(uid, None)
            else:
                repo.members[uid] = level
            out.append(SetResult(uid, True))
        return out

    async def share_with_everyone(self, project: UUID, on: bool) -> None:
        assert self._repo(project).remote_id is None, "企业自己的代码仓库没有「全体成员」"
        self._repo(project).everyone = on

    async def open_account(self, project: UUID, uid: str) -> SetResult:
        assert self._repo(project).remote_id is not None
        if UUID(uid) in self.refuse_accounts:
            return SetResult(UUID(uid), False, "邮箱已被另一个账号使用，请联系代码仓库管理员关联")
        self.accounts.add(UUID(uid))
        return SetResult(UUID(uid), True)

    async def drop_unlinked(self, project: UUID, username: str) -> None:
        del self._repo(project).unlinked[username]

    async def aclose(self) -> None:
        return None


@dataclass
class MemoryStore:
    objects: dict[str, tuple[bytes, datetime]] = field(default_factory=dict)

    async def get(self, key: str) -> bytes | None:
        assert key.startswith(f"{TenantScope.require()}/_wiki/")
        return self.objects[key][0] if key in self.objects else None

    async def open(self, key: str) -> StoredFile | None:
        data = await self.get(key)
        if data is None:
            return None

        async def chunks() -> Any:
            for i in range(0, len(data), 1000):
                yield data[i : i + 1000]

        return StoredFile(len(data), chunks())

    async def size(self, key: str) -> int | None:
        data = await self.get(key)
        return None if data is None else len(data)

    async def put(self, key: str, body: bytes | IO[bytes]) -> None:
        assert key.startswith(f"{TenantScope.require()}/_wiki/")
        data = body if isinstance(body, bytes) else body.read()
        self.objects[key] = (data, datetime.now(UTC))

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    async def purge(
        self, prefix: str, limit: int, *, before: datetime | None = None
    ) -> tuple[int, bool]:
        keys = [
            k
            for k, (_, at) in self.objects.items()
            if k.startswith(prefix) and (before is None or at < before)
        ]
        for k in keys[:limit]:
            del self.objects[k]
        return len(keys[:limit]), len(keys) > limit
