"""流程接口（/api/v1）：发起、流程列表与详情、首节点开始、流程表单、提交评审、评审、终止、追溯、
实时事件、流程空间的文件、等你处理与通知；还有「我」和选人。

★ 流程的执行人、评审人是流程运行判的（模板角色，项目里分配）；这里只判操作码 ∧ 团队级别。
★ 流程表单的两个接口也是数字员工的 MCP 工具（deploy/server/mcp-teamflow.yaml，经 MCP 网关转来，
  X-Auth-Uid = 数字员工）：数字员工不是团队成员，按会话号（X-Thread-Id）找到它所在的节点，再由流程
  运行核对就是这个节点锁定的数字员工。它能不能调、怎么调由 MCP 网关定，改什么按表单规则。
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated, Any, TypedDict
from uuid import UUID

from atlas_base import iso
from atlas_lifecycle import Drain
from atlas_notices import Notices
from atlas_tenancy import TenantScope
from atlas_ucclient import Level, LevelName
from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..access import AccessControl, Action, ActionPolicy, MarketLevel, NameOut, Principal
from ..agentplatform import UploadedOut
from ..db.session import get_sessionmaker
from ..errors import Conflict, Forbidden, Invalid
from ..notices import PROCESS_CHANGED
from ..params import MB, UPLOAD_MAX_MB, teamflow_config
from ..process.form_values import FormOut
from ..process.models import Decision, Process, ProcessNode, ReviewStage
from ..process.status import NodeStatus, ProcessStatus
from ..structure import StructureOut, structure_out
from ..teams.members import PersonOut
from .deps import (
    AccessDep,
    Limit,
    Offset,
    PeopleDep,
    PrincipalDep,
    Services,
    ServicesDep,
    build_services,
)
from .views import (
    EventOut,
    InstructionOut,
    NodeOut,
    NotificationOut,
    ProcessOut,
    ReviewOut,
    SessionOut,
    SubmissionOut,
    event_out,
    instruction_out,
    node_out,
    notification_out,
    process_out,
    review_out,
    session_out,
    submission_out,
)

__all__ = ["router"]

router = APIRouter(prefix="/api/v1", tags=["flow"])

#: 实时推送一次从库里取多少条事件；取满了说明后面还有，接着取
_STREAM_PAGE = 500


# ───────────────────────────── 我、选人


class MeOut(TypedDict):
    id: str
    name: str
    tenant_id: str
    operations: list[str]
    system_tenant: bool
    all_teams_level: LevelName
    market: MarketLevel


@router.get("/me")
async def me(p: PrincipalDep, access: AccessDep) -> MeOut:
    return {
        "id": str(p.uid),
        "name": p.snapshot.name,
        "tenant_id": str(p.tenant),
        "operations": sorted(p.snapshot.operations),
        "system_tenant": p.snapshot.system_tenant,
        "all_teams_level": p.snapshot.team_all.code,
        "market": access.market_level(p),
    }


@router.get("/people")
async def people(p: PrincipalDep, svc: ServicesDep, q: str | None = None) -> list[PersonOut]:
    return await svc.teams.members_acl.people(q)


@router.get("/people/names")
async def people_names(p: PrincipalDep, people: PeopleDep, ids: str = "") -> dict[str, NameOut]:
    uids = []
    for raw in ids.split(","):
        try:
            uids.append(UUID(raw.strip()))
        except ValueError:
            continue
    return await people.names(uids[:200])


# ───────────────────────────── 流程


class StartIn(BaseModel):
    template_id: UUID
    title: str
    #: 流程表单：按字段名称传，值用给人看的写法（选项写文字、是否写「是 / 否」、成员写账号）
    form: dict[str, Any] = Field(default_factory=dict)


class FormIn(BaseModel):
    #: 改了的字段：{字段名称: 新的值}，清空写 null
    changes: dict[str, Any] = Field(min_length=1)
    #: 在哪个步骤里改（步骤页）；流程概览上改不带。数字员工调用时按会话号定，不看这个
    node: str | None = None


class SubmitIn(BaseModel):
    paths: list[str] = Field(min_length=1)


class VoteIn(BaseModel):
    decision: Decision
    comment: str | None = None
    return_to: str | None = None


class TerminateIn(BaseModel):
    reason: str | None = None


class WaitingStep(TypedDict):
    node_id: str
    kind: ReviewStage


class StepBrief(TypedDict):
    id: str
    name: str
    status: NodeStatus
    round: int
    #: 这一步现在谁负责；数字员工开工后是锁定的那个，之前是角色当前分配的
    executors: list[str]
    atlas_agent_id: str | None


class ProcessRow(ProcessOut):
    nodes: list[StepBrief]
    #: 等我评审的步骤
    todos: list[WaitingStep]
    #: 最近一条事件的时间
    updated_at: str | None


class ProcessPageOut(TypedDict):
    data: list[ProcessRow]
    total: int


@router.get("/projects/{project_id}/processes")
async def list_processes(
    project_id: UUID,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
    status: str | None = None,
    q: str | None = None,
    template_id: UUID | None = None,
    mine: bool = False,
    limit: Limit = 20,
    offset: Offset = 0,
) -> ProcessPageOut:
    """一页流程：等我评审的排最前，其余按编号倒序。

    mine = 只看和我有关的：我发起的、等我评审的、我担任执行角色的。
    """
    pr = await svc.projects.get(project_id)
    await access.require(p, Action.PROCESS_VIEW, pr.team_uuid)
    todos: dict[UUID, list[WaitingStep]] = {}
    for t in await svc.inbox.todos(p.uid, project_uuid=pr.uuid):
        todos.setdefault(t.process_uuid, []).append({"node_id": t.node_id, "kind": t.kind})
    procs, total = await svc.process.page(
        pr.uuid,
        uid=p.uid,
        waiting=set(todos),
        status=status,
        q=q,
        template_uuid=template_id,
        mine=mine,
        limit=limit,
        offset=offset,
    )
    ids = [x.uuid for x in procs]
    touched = await svc.process.last_activity(ids)
    # 谁负责：各角色现在的人、数字员工
    tables = await svc.process.roles_of(pr.uuid, procs)
    nodes_of = await svc.process.nodes_of(ids)
    out: list[ProcessRow] = []
    for proc in procs:
        table = tables[proc.template_version_uuid]
        out.append(
            {
                **process_out(proc),
                "nodes": [
                    {
                        "id": n.node_id,
                        "name": n.name,
                        "status": NodeStatus(n.status),
                        "round": n.round,
                        "executors": [str(u) for u in table.members.get(n.exec_role, [])],
                        "atlas_agent_id": n.atlas_agent_id
                        or (a[1] if (a := table.agents.get(n.exec_role)) else None),
                    }
                    for n in nodes_of[proc.uuid]
                ],
                "todos": todos.get(proc.uuid, []),
                "updated_at": iso(touched.get(proc.uuid)),
            }
        )
    return {"data": out, "total": total}


@router.post("/projects/{project_id}/processes", status_code=201)
async def start_process(
    project_id: UUID, body: StartIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> ProcessOut:
    pr = await svc.projects.get(project_id)
    await access.require(p, Action.PROCESS_RUN, pr.team_uuid)
    proc = await svc.process.start(
        pr.uuid, body.template_id, body.title, actor=p.uid, form=body.form
    )
    return process_out(proc)


async def _process(
    svc: Services, access: AccessControl, p: Principal, process_id: UUID, action: Action
) -> Process:
    proc = await svc.process.get(process_id)
    await access.require(p, action, proc.team_uuid)
    return proc


class OpenReviewOut(TypedDict):
    stage: ReviewStage
    reviewers: list[str]
    i_can_vote: bool


class ProcessNodeOut(NodeOut):
    executors: list[str]
    i_am_executor: bool
    session: SessionOut
    open_review: OpenReviewOut | None
    latest_submission: SubmissionOut | None


class ProcessDetailOut(ProcessOut):
    structure: StructureOut
    nodes: list[ProcessNodeOut]
    roles: dict[str, list[str]]
    can_run: bool
    can_terminate: bool


@router.get("/processes/{process_id}")
async def get_process(
    process_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> ProcessDetailOut:
    proc = await _process(svc, access, p, process_id, Action.PROCESS_VIEW)
    s = await svc.process.structure_of(proc)
    table = await svc.process.roles(proc)
    can_run = (
        p.has(ActionPolicy.rule(Action.PROCESS_RUN)[0])
        and (await access.team_level(p, proc.team_uuid)) >= Level.WRITE
    )
    rows = (await svc.process.nodes_of([proc.uuid]))[proc.uuid]
    ids = [n.uuid for n in rows]
    sessions = await svc.collab.sessions_of(ids)
    reviews = await svc.process.open_reviews(ids)
    submitted = await svc.process.latest_submissions(ids)
    nodes: list[ProcessNodeOut] = []
    for n in rows:
        ns, rr, last = sessions.get(n.uuid), reviews.get(n.uuid), submitted.get(n.uuid)
        executor = p.uid in table.members.get(n.exec_role, [])
        nodes.append(
            {
                **node_out(n),
                "executors": [str(u) for u in table.members.get(n.exec_role, [])],
                "i_am_executor": executor and can_run,
                "session": session_out(
                    ns, can_send=executor and can_run and svc.collab.can_send(n, ns)
                ),
                "open_review": (
                    {
                        "stage": rr.stage,
                        "reviewers": list(rr.reviewers),
                        "i_can_vote": str(p.uid) in rr.reviewers and can_run,
                    }
                    if rr
                    else None
                ),
                "latest_submission": submission_out(last) if last else None,
            }
        )
    return {
        **process_out(proc),
        "structure": structure_out(s),
        "nodes": nodes,
        "roles": {k: [str(u) for u in v] for k, v in table.members.items()},
        "can_run": can_run,
        "can_terminate": can_run
        and proc.status == ProcessStatus.RUNNING
        and (
            proc.started_by == p.uid or (await access.team_level(p, proc.team_uuid)) >= Level.OWNER
        ),
    }


class NodeDetailOut(NodeOut):
    process: ProcessOut
    executors: list[str]
    i_am_executor: bool
    session: SessionOut
    submissions: list[SubmissionOut]
    reviews: list[ReviewWithFilesOut]
    instructions: list[InstructionOut]


@router.get("/processes/{process_id}/nodes/{node_id}")
async def get_node(
    process_id: UUID, node_id: str, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> NodeDetailOut:
    proc = await _process(svc, access, p, process_id, Action.PROCESS_VIEW)
    n = await svc.process.node(proc, node_id)
    executors = await svc.process.executors(proc, n)
    can_run = (
        p.has(ActionPolicy.rule(Action.PROCESS_RUN)[0])
        and (await access.team_level(p, proc.team_uuid)) >= Level.WRITE
    )
    ns = await svc.collab.session_of(n.uuid)
    executor = p.uid in executors and can_run
    return {
        **node_out(n),
        "process": process_out(proc),
        "executors": [str(u) for u in executors],
        "i_am_executor": executor,
        "session": session_out(ns, can_send=executor and svc.collab.can_send(n, ns)),
        "submissions": [submission_out(x) for x in await svc.process.submissions(n)],
        "reviews": await _reviews_out(svc, n),
        "instructions": [instruction_out(i) for i in await svc.collab.instructions(n.uuid)],
    }


class ReviewWithFilesOut(ReviewOut):
    #: 这一轮审的文件：准出是本步骤的提交，准入是上一步的提交
    files: list[str]


async def _reviews_out(svc: Services, n: ProcessNode) -> list[ReviewWithFilesOut]:
    """评审记录：每一轮带上它审的文件（准出是本节点的提交，准入是上游的提交）。"""
    reviews = await svc.process.reviews(n)
    ids = [UUID(x) for r, _ in reviews for x in r.submissions]
    subs = await svc.process.submissions_by_uuid(ids)
    out: list[ReviewWithFilesOut] = []
    for r, votes in reviews:
        files = [path for x in r.submissions if (sub := subs.get(UUID(x))) for path in sub.paths]
        out.append({**review_out(r, votes), "files": files})
    return out


# ───────────────────────────── 流程表单


async def _agent_node(svc: Services, request: Request, process_id: UUID) -> str:
    """数字员工的调用：按 MCP 网关转来的会话号找它所在的节点，要是这条流程的、会话在协同中。"""
    ns = await svc.collab.node_of_thread((request.headers.get("x-thread-id") or "").strip())
    if ns is None or ns.process_uuid != process_id:
        raise Forbidden("NOT_NODE_SESSION", "只能在这条流程的节点会话里读、改它的表单")
    if ns.state != "active":
        raise Conflict("NODE_SESSION_PAUSED", "这个节点现在不能改表单：在评审中、被接管或已停下")
    _, n = await svc.process.node_by_uuid(ns.node_uuid)
    return n.node_id


@router.get("/processes/{process_id}/form")
async def get_form(
    process_id: UUID,
    request: Request,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
    node: str | None = None,
) -> FormOut:
    """读表单：字段（定义 + value 存的值、input 接口写法、text 给人看的）、规则、进行中的节点还缺
    哪些（missing）、交过不能清空的（locked）；带了阶段再给这个阶段要填和能改的（stage）。"""
    if p.delegated:
        node = await _agent_node(svc, request, process_id)
    else:
        await _process(svc, access, p, process_id, Action.PROCESS_VIEW)
    return (await svc.process.form(process_id, node_id=node)).json()


@router.patch("/processes/{process_id}/form")
async def update_form(
    process_id: UUID,
    body: FormIn,
    request: Request,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
) -> FormOut:
    """改表单：只交改了的字段，按字段合并；按表单规则查，有一条不过整次不改（422，details.violations）。"""
    if p.delegated and p.auth_uid is not None:
        node = await _agent_node(svc, request, process_id)
        view = await svc.process.update_form(
            process_id, body.changes, actor=p.auth_uid, node_id=node, agent=True
        )
    else:
        await _process(svc, access, p, process_id, Action.PROCESS_RUN)
        view = await svc.process.update_form(
            process_id, body.changes, actor=p.uid, node_id=body.node
        )
    return view.json()


@router.post("/processes/{process_id}/nodes/{node_id}/begin")
async def begin_node(
    process_id: UUID, node_id: str, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> NodeOut:
    await _process(svc, access, p, process_id, Action.PROCESS_RUN)
    return node_out(await svc.process.begin(process_id, node_id, actor=p.uid))


@router.post("/processes/{process_id}/nodes/{node_id}/submissions", status_code=201)
async def submit(
    process_id: UUID,
    node_id: str,
    body: SubmitIn,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
) -> ReviewOut:
    await _process(svc, access, p, process_id, Action.PROCESS_RUN)
    rr = await svc.process.submit(process_id, node_id, body.paths, actor=p.uid)
    return review_out(rr, [])


@router.post("/processes/{process_id}/nodes/{node_id}/votes")
async def vote(
    process_id: UUID,
    node_id: str,
    body: VoteIn,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
) -> NodeOut:
    await _process(svc, access, p, process_id, Action.PROCESS_RUN)
    n = await svc.process.vote(
        process_id, node_id, body.decision, body.comment, body.return_to, actor=p.uid
    )
    return node_out(n)


@router.post("/processes/{process_id}/terminate")
async def terminate(
    process_id: UUID, body: TerminateIn, p: PrincipalDep, access: AccessDep, svc: ServicesDep
) -> ProcessOut:
    proc = await _process(svc, access, p, process_id, Action.PROCESS_RUN)
    owner = (await access.team_level(p, proc.team_uuid)) >= Level.OWNER
    return process_out(
        await svc.process.terminate(process_id, body.reason, actor=p.uid, is_owner=owner)
    )


@router.get("/processes/{process_id}/events")
async def trace(
    process_id: UUID,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
    after: int = 0,
    node: str | None = None,
    type: list[str] | None = Query(default=None),
) -> list[EventOut]:
    proc = await _process(svc, access, p, process_id, Action.PROCESS_VIEW)
    return [
        event_out(e) for e in await svc.process.events(proc, after=after, node_id=node, types=type)
    ]


@router.get("/processes/{process_id}/stream", response_class=StreamingResponse)
async def stream(
    process_id: UUID,
    request: Request,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
    after: int = 0,
) -> StreamingResponse:
    """本流程的实时事件（SSE）：有新事件（PROCESS_CHANGED，哪个副本写的都一样）就按游标从库里取；
    没有通知时每 15 秒自己取一次，顺便发心跳。鉴权完先还数据库连接。

    ★ 本副本要停了就结束这条流：浏览器带着游标自己重连，落到别的副本。
    """
    proc = await _process(svc, access, p, process_id, Action.PROCESS_VIEW)
    last = request.headers.get("last-event-id")
    cursor = int(last) if last and last.isdigit() else after
    tenant = p.tenant
    await svc.session.commit()
    await svc.session.close()
    state = request.app.state
    notices: Notices = state.notices
    drain: Drain = state.drain

    async def frames() -> AsyncIterator[bytes]:
        nonlocal cursor
        with TenantScope.enter(tenant):
            changes = notices.watch(PROCESS_CHANGED, proc.uuid)
        async with changes as changed:
            yield b": connected\n\n"
            while True:
                with TenantScope.enter(tenant):
                    async with get_sessionmaker()() as s:
                        events = await build_services(
                            s, state.uc, state.atlas, notices
                        ).process.events(proc, after=cursor, limit=_STREAM_PAGE)
                for e in events:
                    cursor = e.seq
                    data = json.dumps(event_out(e), ensure_ascii=False)
                    yield f"id: {e.seq}\nevent: {e.type}\ndata: {data}\n\n".encode()
                if drain.draining:
                    return
                if len(events) < _STREAM_PAGE and not await changed.wait():
                    yield b": ping\n\n"
                if await request.is_disconnected():
                    return

    return StreamingResponse(
        frames(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )


# ───────────────────────────── 流程空间


class SpaceEntryOut(TypedDict):
    path: str
    name: str
    is_dir: bool
    size: int | None
    modified_at: str | None
    node: str | None
    uploaded_by: str | None


class SpaceOut(TypedDict):
    dir: str
    truncated: bool
    upload_max_bytes: int
    entries: list[SpaceEntryOut]


@router.get("/processes/{process_id}/space")
async def space_list(
    process_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep, dir: str = ""
) -> SpaceOut:
    proc = await _process(svc, access, p, process_id, Action.PROCESS_VIEW)
    got = await svc.spaces.list(proc.space_uuid, dir)
    uploads = {
        e.data.get("path"): str(e.actor)
        for e in await svc.process.events(proc, types=["space.uploaded"], limit=5000)
    }
    return {
        "dir": got.dir,
        "truncated": got.truncated,
        #: 上传的单个文件上限（系统参数 space.upload_max_mb）：页面上提示用
        "upload_max_bytes": await teamflow_config().get(UPLOAD_MAX_MB) * MB,
        "entries": [
            {
                "path": x.path,
                "name": x.name,
                "is_dir": x.is_dir,
                "size": x.size,
                "modified_at": x.modified_at,
                "node": x.node,
                "uploaded_by": uploads.get(x.path),
            }
            for x in got.entries
        ],
    }


@router.get("/processes/{process_id}/space/download", response_class=StreamingResponse)
async def space_download(
    process_id: UUID, p: PrincipalDep, access: AccessDep, svc: ServicesDep, path: str
) -> StreamingResponse:
    from urllib.parse import quote

    proc = await _process(svc, access, p, process_id, Action.PROCESS_VIEW)
    size, body = await svc.spaces.read(proc.space_uuid, path)
    name = path.rstrip("/").rsplit("/", 1)[-1] or "file"
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}
    if size:
        headers["Content-Length"] = str(size)
    return StreamingResponse(body, media_type="application/octet-stream", headers=headers)


@router.put("/processes/{process_id}/space", status_code=201)
async def space_upload(
    process_id: UUID,
    request: Request,
    p: PrincipalDep,
    access: AccessDep,
    svc: ServicesDep,
    path: str,
) -> UploadedOut:
    proc = await _process(svc, access, p, process_id, Action.PROCESS_RUN)
    data = await request.body()
    limit_mb = await teamflow_config().get(UPLOAD_MAX_MB)
    if len(data) > limit_mb * MB:
        raise Invalid("FILE_TOO_LARGE", f"单个文件不能超过 {limit_mb} MB")
    got = await svc.spaces.upload(proc.space_uuid, path, data)
    await svc.process.record(
        proc.uuid, "space.uploaded", actor=p.uid, path=got["path"], size=len(data)
    )
    return got


# ───────────────────────────── 等你处理与通知


class ReadIn(BaseModel):
    ids: list[UUID] | None = None


class BindAccountIn(BaseModel):
    account: str


class TodoOut(TypedDict):
    kind: ReviewStage
    process_id: str
    process_code: str
    process_title: str
    project_id: str
    team_id: str
    node_id: str
    node_name: str
    since: str


@router.get("/todos")
async def todos(p: PrincipalDep, svc: ServicesDep, project_id: UUID | None = None) -> list[TodoOut]:
    return [
        {
            "kind": t.kind,
            "process_id": str(t.process_uuid),
            "process_code": f"F-{t.process_no}",
            "process_title": t.process_title,
            "project_id": str(t.project_uuid),
            "team_id": str(t.team_uuid),
            "node_id": t.node_id,
            "node_name": t.node_name,
            "since": iso(t.since),
        }
        for t in await svc.inbox.todos(p.uid, project_uuid=project_id)
    ]


class NotificationPageOut(TypedDict):
    unread: int
    items: list[NotificationOut]
    next_cursor: str | None


@router.get("/notifications")
async def notifications(
    p: PrincipalDep,
    svc: ServicesDep,
    unread: bool = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    cursor: Annotated[str | None, Query(description="上一页的 next_cursor")] = None,
) -> NotificationPageOut:
    """我的通知，最近改过的在前。unread（数字）是全部未读的条数，和翻到第几页无关。"""
    page = await svc.inbox.notifications(p.uid, unread_only=unread, limit=limit, cursor=cursor)
    return {
        "unread": await svc.inbox.unread(p.uid),
        "items": [notification_out(n) for n in page.items],
        "next_cursor": page.next_cursor,
    }


@router.post("/notifications/read")
async def mark_read(body: ReadIn, p: PrincipalDep, svc: ServicesDep) -> dict[str, bool]:
    await svc.inbox.mark_read(p.uid, body.ids)
    return {"ok": True}


@router.get("/me/channels")
async def my_channels(p: PrincipalDep, svc: ServicesDep) -> dict[str, str]:
    return {b.channel: b.account for b in await svc.inbox.bindings(p.uid)}


@router.put("/me/channels/{channel}")
async def bind_channel(
    channel: str, body: BindAccountIn, p: PrincipalDep, svc: ServicesDep
) -> dict[str, str]:
    b = await svc.inbox.bind(p.uid, channel, body.account)
    return {b.channel: b.account}


@router.delete("/me/channels/{channel}")
async def unbind_channel(channel: str, p: PrincipalDep, svc: ServicesDep) -> dict[str, bool]:
    await svc.inbox.unbind(p.uid, channel)
    return {"ok": True}
