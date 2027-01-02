from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import iterate_in_threadpool

from ...app_workspaces import AppWorkspaces, SpaceReleased
from ...auth.agent_access import AgentAccess
from ...auth.authz import PrincipalDep, ensure_thread_owner
from ...auth.dependency import uc_client
from ...auth.service import AuthService
from ...db.models import Agent, MessageFeedback, Thread
from ...deps import (
    AgentServiceDep,
    ExecutorDep,
    RedisDep,
    RunServiceDep,
    SessionDep,
    SettingsDep,
    ThreadFilesDep,
    ThreadServiceDep,
    ThreadStreamDep,
    get_executor,
)
from ...device.files import ChangeList, DeviceFiles, DirPage
from ...device.gateway import DeviceGateway
from ...errors import Forbidden, NotFound
from ...i18n import t
from ...redisx import shared_events_redis
from ...reminders import Viewing
from ...repositories.feedback import FeedbackRepository
from ...repositories.thread import ThreadRepository
from ...schemas.run import (
    PendingInputChange,
    PendingInputList,
    PendingInputOut,
    RunAccepted,
    RunCreate,
)
from ...schemas.thread import (
    FeedbackIn,
    FeedbackListOut,
    FeedbackOut,
    MessageListOut,
    PreviewSessionOut,
    SandboxExecIn,
    SandboxExecOut,
    ThreadBatchIn,
    ThreadBatchOut,
    ThreadBriefOut,
    ThreadCreate,
    ThreadListOut,
    ThreadOut,
    ThreadUpdate,
    WorkspaceFilesOut,
)
from ...schemas.workspace import WorkspacePathOut
from ...services.context import CompactedOut, ContextPanel, ThreadContextOut
from ...services.interjection import Interjections
from ...services.preview import PreviewTokens
from ...services.workspace import WorkspaceService
from ...settings import Settings
from ...stream.relay import EventRelay
from .workspace import capacity, read_upload, workspace_limits

router = APIRouter(prefix="/threads", tags=["threads"])

SSE_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.get("", response_model=ThreadListOut)
async def list_threads(
    service: ThreadServiceDep,
    principal: PrincipalDep,
    thread_status: Annotated[str | None, Query(alias="status")] = None,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    q: Annotated[
        str | None, Query(max_length=200, description="按标题、智能体名、对话内容找")
    ] = None,
    origin: Annotated[
        Literal["direct", "app"] | None,
        Query(description="direct = 自己发起的；app = 业务应用（如 TeamFlow）建的；不传 = 全部"),
    ] = None,
) -> ThreadListOut:
    """只列本主体的根会话（权限设计 §7.4）。"""
    return await service.list(
        owner=principal.uid,
        status=thread_status,
        cursor=cursor,
        limit=limit,
        q=q,
        origin=origin,
    )


@router.post("", response_model=ThreadOut, status_code=status.HTTP_201_CREATED)
async def create_thread(
    payload: ThreadCreate, service: ThreadServiceDep, principal: PrincipalDep
) -> ThreadOut:
    return await service.create(payload, principal=principal)


@router.post("/batch", response_model=ThreadBatchOut)
async def batch_threads(
    body: ThreadBatchIn, session: SessionDep, principal: PrincipalDep
) -> ThreadBatchOut:
    """按 id 一次取自己建的几个会话的标题（记忆页的出处）。"""
    found = await ThreadRepository(session).by_ids(body.ids)
    return ThreadBatchOut(
        data=[
            ThreadBriefOut(id=t.thread_uuid, title=t.title, parent_thread_id=t.parent_thread_uuid)
            for t in found.values()
            if t.created_by_uuid == principal.uid
        ]
    )


@router.get("/{thread_id}", response_model=ThreadOut)
async def get_thread(
    thread_id: UUID, service: ThreadServiceDep, session: SessionDep, principal: PrincipalDep
) -> ThreadOut:
    await ensure_thread_owner(session, thread_id, principal)
    return await service.get(thread_id)


@router.patch("/{thread_id}", response_model=ThreadOut)
async def update_thread(
    thread_id: UUID,
    payload: ThreadUpdate,
    service: ThreadServiceDep,
    session: SessionDep,
    principal: PrincipalDep,
) -> ThreadOut:
    """改标题会把 title_source 置为 manual —— 自动生成不再覆盖它（决策 5）。"""
    await ensure_thread_owner(session, thread_id, principal, write=True)
    return await service.update(thread_id, payload)


@router.delete("/{thread_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_thread(
    thread_id: UUID,
    service: ThreadServiceDep,
    session: SessionDep,
    principal: PrincipalDep,
    request: Request,
) -> Response:
    """真删：连同整棵子会话树和挂在上面的行（ThreadRepository.delete）。

    还有一轮在排队或在跑时 409；挂起中的（等审批、等回答）当场取消后再删。
    """

    async def cancel(run_id: UUID) -> None:
        await get_executor(request).cancel(run_id)

    await ensure_thread_owner(session, thread_id, principal, write=True)
    await service.delete(thread_id, cancel=cancel)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{thread_id}/files", response_model=WorkspaceFilesOut)
async def list_files(
    thread_id: UUID, files: ThreadFilesDep, session: SessionDep, principal: PrincipalDep
) -> WorkspaceFilesOut:
    """会话工作区里的文件 —— 直接列对象存储，包括 acp 子智能体在 Pod 里写的产物。"""
    await ensure_thread_owner(session, thread_id, principal)
    return await files.list(thread_id)


@router.post("/{thread_id}/files/preview", response_model=PreviewSessionOut)
async def create_preview(
    thread_id: UUID,
    request: Request,
    session: SessionDep,
    redis: RedisDep,
    settings: SettingsDep,
    principal: PrincipalDep,
) -> PreviewSessionOut:
    """签发文件预览令牌。站点在 GET /v1/previews/{token}/… 下（见 api/v1/previews.py）。

    ★ 令牌本身就是访问凭据（预览站点不带 Cookie）：只给会话所有者签发。
    """
    await ensure_thread_owner(session, thread_id, principal)
    service = PreviewTokens(redis, settings)
    thread = await _device_thread(session, thread_id)
    if thread is not None:
        target = await DeviceFiles(DeviceGateway(settings), session).target(principal.uid, thread)
        token, expires_at = await service.issue_device(target)
    else:
        token, expires_at = await service.issue(ThreadRepository(session), thread_id)
    return PreviewSessionOut(
        base_url=service.base_url(token, request_base=str(request.base_url)),
        expires_at=expires_at,
    )


@router.get("/{thread_id}/files/download", response_class=StreamingResponse)
async def download_file(
    thread_id: UUID,
    request: Request,
    workspace: ThreadFilesDep,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
    path: Annotated[str, Query(min_length=1)],
) -> StreamingResponse:
    """下载工作区里的一个文件（流式，不整个读进内存）。本机 CLI 会话从电脑上现读。"""
    await ensure_thread_owner(session, thread_id, principal)
    name = path.rstrip("/").rsplit("/", 1)[-1] or "file"
    disposition = f"attachment; filename*=UTF-8''{quote(name)}"
    thread = await _device_thread(session, thread_id)
    if thread is not None:
        files = DeviceFiles(DeviceGateway(settings), session)
        limits = await request.app.state.runtime_config.device_file_limits()
        fetched = await files.fetch(
            await files.target(principal.uid, thread),
            path,
            limit_mb=limits.download_max_mb,
            download=True,
        )
        assert fetched.body is not None
        return StreamingResponse(
            fetched.body,
            media_type="application/octet-stream",
            headers={"Content-Disposition": disposition, "Content-Length": str(fetched.length)},
        )
    body, size = await workspace.open(thread_id, path)
    headers = {"Content-Disposition": disposition, "Content-Length": str(size)}
    return StreamingResponse(
        iterate_in_threadpool(body.iter_chunks(64 * 1024)),
        media_type="application/octet-stream",
        headers=headers,
    )


@router.get("/{thread_id}/device-files/changes", response_model_exclude_unset=True)
async def device_file_changes(
    thread_id: UUID, session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> ChangeList:
    """本机 CLI 会话：项目目录里还没提交的改动（git 仓库才有）→ {is_repo, entries}。

    「改动」是工作区相对最近一次提交的，包括用户自己改的，不精确对应这个会话做了什么。
    """
    await ensure_thread_owner(session, thread_id, principal)
    files = DeviceFiles(DeviceGateway(settings), session)
    return await files.changes(await files.target(principal.uid, await _thread(session, thread_id)))


@router.get("/{thread_id}/device-files/list", response_model_exclude_unset=True)
async def device_file_list(
    thread_id: UUID,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
    path: Annotated[str, Query(max_length=1024)] = "",
) -> DirPage:
    """本机 CLI 会话：按目录一层层浏览 → {entries: [{name, is_dir, size, modified_at, version}],
    truncated}。一层太多时只给前面一部分（truncated）。"""
    await ensure_thread_owner(session, thread_id, principal)
    files = DeviceFiles(DeviceGateway(settings), session)
    target = await files.target(principal.uid, await _thread(session, thread_id))
    return await files.list_dir(target, path)


async def _thread(session: AsyncSession, thread_id: UUID) -> Thread:
    thread = await session.scalar(select(Thread).where(Thread.thread_uuid == thread_id))
    if thread is None:
        raise NotFound(t("chat.missing"))
    return thread


async def _device_thread(session: AsyncSession, thread_id: UUID) -> Thread | None:
    thread = await _thread(session, thread_id)
    return thread if thread.device_uuid is not None else None


@router.put("/{thread_id}/files", status_code=status.HTTP_201_CREATED)
async def upload_file(
    thread_id: UUID,
    request: Request,
    files: ThreadFilesDep,
    session: SessionDep,
    settings: SettingsDep,
    principal: PrincipalDep,
    path: Annotated[str, Query(min_length=1, max_length=1024)],
) -> WorkspacePathOut:
    """把请求体原样写成工作目录里的一个文件（覆盖同名）。与 download 对称。

    用途：用户给智能体准备输入文件；评测给任务准备初始工作区（doc/agent-eval-design.html）。
    ★ 单个文件上限、存储配额与工作空间上传同一套（运行期配置 workspace.*）：工作目录就在工作空间里。
    """
    await ensure_thread_owner(session, thread_id, principal, write=True)
    limits = await workspace_limits(request)
    data = await read_upload(request, limits.upload_max)
    owner = await session.scalar(select(Thread.owner_uuid).where(Thread.thread_uuid == thread_id))
    if owner is not None:
        workspace = WorkspaceService(session, settings, capacity(request))
        await workspace.check_upload(owner, len(data), limits)
    size = await files.put(thread_id, path, data)
    return WorkspacePathOut(path=path, size=size)


@router.post("/{thread_id}/sandbox/exec", response_model=SandboxExecOut)
async def exec_in_sandbox(
    thread_id: UUID,
    payload: SandboxExecIn,
    files: ThreadFilesDep,
    session: SessionDep,
    principal: PrincipalDep,
) -> SandboxExecOut:
    """在会话正在运行的评测档沙箱里执行一条命令，等它结束后返回输出。

    用途：评测在 Agent 留下的现场里校验（Terminal-Bench 的 tests/test.sh）。
    409 = 没有正在运行的沙箱（不会为它新建）；403 = 不是评测档；503 = 执行途中沙箱没了。
    """
    await ensure_thread_owner(session, thread_id, principal, write=True)
    return await files.exec(thread_id, payload)


def _relay(settings: Settings) -> EventRelay:
    return EventRelay(shared_events_redis(), ttl_s=settings.run_events_ttl_s)


class CompactIn(BaseModel):
    focus: str = Field(default="", max_length=2000)


@router.get("/{thread_id}/context")
async def get_context(
    thread_id: UUID, session: SessionDep, settings: SettingsDep, principal: PrincipalDep
) -> ThreadContextOut:
    """会话的上下文状态：最近一次模型调用的构成与用量、最近一次压缩写的摘要。"""
    await ensure_thread_owner(session, thread_id, principal)
    return await ContextPanel(session, settings, _relay(settings)).status(thread_id)


@router.post("/{thread_id}/compact")
async def compact_thread(
    thread_id: UUID,
    body: CompactIn,
    session: SessionDep,
    settings: SettingsDep,
    executor: ExecutorDep,
    principal: PrincipalDep,
) -> CompactedOut:
    """手动压缩：把前面的对话写成一份摘要，只留最后一轮原样，下一轮生效。"""
    await ensure_thread_owner(session, thread_id, principal, write=True)
    builder = getattr(executor, "model_builder", None)
    panel = ContextPanel(session, settings, _relay(settings), builder)
    return await panel.compact(thread_id, focus=body.focus)


@router.post(
    "/{thread_id}/runs",
    response_model=RunAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
async def create_run(
    thread_id: UUID,
    payload: RunCreate,
    request: Request,
    service: RunServiceDep,
    agents: AgentServiceDep,
    session: SessionDep,
    principal: PrincipalDep,
    settings: SettingsDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> RunAccepted:
    """发消息 + 创建 run，立刻返回 run_id；事件走 GET /runs/{id}/events。

    同一会话串行。已有运行中的 run 时返回 409；带 interject 的当成中途插话，
    等这一步做完交给它，返回的 status 是 waiting。
    带 Idempotency-Key 时重复提交返回同一个 run，不会变成两条消息（§11.2）。
    """
    await ensure_thread_owner(session, thread_id, principal, write=True)
    agent = await session.scalar(
        select(Agent)
        .join(Thread, Thread.agent_uuid == Agent.agent_uuid)
        .where(Thread.thread_uuid == thread_id)
    )
    if agent is not None:
        uc = uc_client(request)
        try:
            await AgentAccess(uc).require_use(principal, agent)
        except Forbidden:
            if uc is not None:
                await AuthService(session, settings, uc).require_active(principal.auth_uid)
            raise
    space = await session.scalar(
        select(Thread.app_workspace_uuid).where(Thread.thread_uuid == thread_id)
    )
    if space is not None and await AppWorkspaces(session, settings).released(space):
        raise SpaceReleased(t("chat.appWorkspaceReleased"), app_workspace=str(space))
    version_id = None
    preview = await session.scalar(select(Thread.status).where(Thread.thread_uuid == thread_id))
    if preview == "preview" and agent is not None:
        version_id = await agents.preview_version(agent.agent_uuid, user_id=principal.uid)
    key = f"{principal.uid}:{idempotency_key}" if idempotency_key else None
    return await service.create(
        thread_id,
        payload,
        idempotency_key=key,
        initiator=principal.uid,
        auth_uid=principal.auth_uid,
        agent_version_id=version_id,
        timezone=principal.timezone,
    )


@router.get("/{thread_id}/inputs")
async def list_inputs(
    thread_id: UUID, session: SessionDep, principal: PrincipalDep
) -> PendingInputList:
    """中途插的话里还没交给模型的，和运行没跑完退回来的。"""
    await ensure_thread_owner(session, thread_id, principal)
    return await Interjections(session).of_thread(thread_id)


@router.patch("/{thread_id}/inputs/{input_id}")
async def change_input(
    thread_id: UUID,
    input_id: UUID,
    payload: PendingInputChange,
    session: SessionDep,
    principal: PrincipalDep,
) -> PendingInputOut:
    """改一句还没交给模型的插话；已经交出去的返回 409。"""
    await ensure_thread_owner(session, thread_id, principal, write=True)
    return await Interjections(session).change(thread_id, input_id, payload.content)


@router.delete("/{thread_id}/inputs/{input_id}", status_code=status.HTTP_204_NO_CONTENT)
async def withdraw_input(
    thread_id: UUID, input_id: UUID, session: SessionDep, principal: PrincipalDep
) -> Response:
    """撤回一句插话；已经交给模型的返回 409。"""
    await ensure_thread_owner(session, thread_id, principal, write=True)
    await Interjections(session).withdraw(thread_id, input_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{thread_id}/events", response_class=StreamingResponse)
async def stream_thread_events(
    thread_id: UUID,
    stream: ThreadStreamDep,
    session: SessionDep,
    principal: PrincipalDep,
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    after_seq: Annotated[int | None, Query(ge=0)] = None,
) -> StreamingResponse:
    """一条会话的 SSE 事件流 —— 该会话下**所有** run 的事件，含子智能体的。

    与 `GET /runs/{id}/events` 的三处差别（doc/detail/suspension.html §04）：

      · 永不自动结束。终态事件不再是关闭信号 —— 一轮跑完后面还有下一轮。
        这是子 run 的过程（含审批弹窗）能被看见的前提。
      · id 写 `thread_seq`（会话内单调），不是 run 内的 seq。
      · 首连只回放最近 N 条（sse_thread_replay_events）。带游标的重连不受
        此限 —— 那时要补的是缺口。

    ★ 游标缺省值是 None 而不是 0，两者语义不同：None = 「我没有游标，给我
      默认窗口」，0 = 「从头给我」。用 0 当缺省会让每次打开老会话都全量回放。
    """
    resume_from: int | None = None
    if last_event_id and last_event_id.isdigit():
        resume_from = int(last_event_id)
    if after_seq is not None:
        resume_from = after_seq if resume_from is None else max(resume_from, after_seq)

    await ensure_thread_owner(session, thread_id, principal)
    frames = await stream.open(thread_id, after_seq=resume_from)
    return StreamingResponse(
        frames,
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.put("/{thread_id}/viewed", status_code=status.HTTP_204_NO_CONTENT)
async def mark_viewed(
    thread_id: UUID, session: SessionDep, redis: RedisDep, principal: PrincipalDep
) -> None:
    """页面正显示着这段对话，正在看的人不发「做完了」的提醒。

    打开时、一轮结束时各报一次，进行中每 30 秒报一次；页面切到后台就不报。
    """
    await ensure_thread_owner(session, thread_id, principal)
    await Viewing(redis).mark(thread_id, principal.uid)


@router.get("/{thread_id}/messages", response_model=MessageListOut)
async def list_messages(
    thread_id: UUID,
    service: ThreadServiceDep,
    session: SessionDep,
    principal: PrincipalDep,
    cursor: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> MessageListOut:
    """倒序分页，返回**完整原文**：压缩只改交给模型的那一份，不动原文。"""
    await ensure_thread_owner(session, thread_id, principal)
    return await service.list_messages(thread_id, cursor=cursor, limit=limit)


def _feedback_out(row: MessageFeedback) -> FeedbackOut:
    return FeedbackOut.model_validate(
        {
            "message_id": row.message_uuid,
            "rating": row.rating,
            "reasons": row.reasons,
            "comment": row.comment,
        }
    )


@router.get("/{thread_id}/feedback", response_model=FeedbackListOut)
async def list_feedback(
    thread_id: UUID, session: SessionDep, principal: PrincipalDep
) -> FeedbackListOut:
    """我对这条会话里各条回答的反馈：刷新后按钮仍显示我点过的那个。"""
    await ensure_thread_owner(session, thread_id, principal)
    rows = await FeedbackRepository(session).of_thread(thread_id, user_id=principal.uid)
    return FeedbackListOut(data=[_feedback_out(r) for r in rows])


@router.put("/{thread_id}/messages/{message_id}/feedback", response_model=FeedbackOut)
async def put_feedback(
    thread_id: UUID,
    message_id: UUID,
    payload: FeedbackIn,
    session: SessionDep,
    principal: PrincipalDep,
) -> FeedbackOut:
    """有帮助 / 没帮助。再点一次就是改（一个人对一条回答只有一条）。"""
    await ensure_thread_owner(session, thread_id, principal)
    repo = FeedbackRepository(session)
    message = await repo.assistant_message(thread_id, message_id)
    if message is None:
        raise NotFound(t("chat.noAnswer"), message_id=str(message_id))
    row = await repo.upsert(
        message,
        user_id=principal.uid,
        rating=payload.rating,
        reasons=payload.reasons,
        comment=payload.comment,
    )
    return _feedback_out(row)


@router.delete(
    "/{thread_id}/messages/{message_id}/feedback", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_feedback(
    thread_id: UUID, message_id: UUID, session: SessionDep, principal: PrincipalDep
) -> Response:
    """撤回反馈（再点一次已选中的按钮）。"""
    await ensure_thread_owner(session, thread_id, principal)
    await FeedbackRepository(session).remove(message_id, user_id=principal.uid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
