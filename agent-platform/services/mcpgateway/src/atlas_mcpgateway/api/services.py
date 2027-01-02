from __future__ import annotations

import time

from fastapi import APIRouter, Depends
from opentelemetry import trace

from ..catalog.service import NewTool, ToolChange
from ..db.models import McpService
from ..errors import Forbidden, Invalid
from ..i18n import t
from ..invocation.rejection import Rejection
from ..onboarding.detect import Where
from ..upstream.credentials import UpstreamCredential
from ..upstream.kinds import ServiceKind
from .board import uid_of
from .deps import (
    BoardDep,
    CatalogDep,
    InvocationDep,
    KeysDep,
    ManagerDep,
    OnboardingDep,
    OperatorDep,
    SessionDep,
    SettingsDep,
    verified_tenant,
)
from .parts import credential_of, file_of
from .schemas import (
    ConnectIn,
    CredentialIn,
    DescribeIn,
    DiscoveredOut,
    ImportIn,
    MeOut,
    MoveIn,
    RediscoverIn,
    RpcErrorOut,
    ServiceDetailOut,
    ServiceOut,
    ServicePatch,
    ToolIn,
    ToolOut,
    ToolPatch,
    ToolSwitchIn,
    TryIn,
    TryOut,
)
from .views import discovered_out, tool_out

router = APIRouter(prefix="/api/v1", tags=["services"], dependencies=[Depends(verified_tenant)])
_tracer = trace.get_tracer("atlas_mcpgateway")


@router.get("/me")
async def me(operator: OperatorDep, keys: KeysDep, settings: SettingsDep) -> MeOut:
    uid = uid_of(operator)
    key = await keys.user_key(uid) if uid is not None else None
    return MeOut(
        uid=operator.uid,
        can_manage=operator.can_manage,
        has_key=key is not None and key.issued,
        public_url=settings.public_url.rstrip("/") or None,
    )


@router.get("/services", response_model=list[ServiceOut])
async def list_services(board: BoardDep) -> list[ServiceOut]:
    """已启用的全企业都看得到，不能使用的也列出来；草稿、停用的只有管理员和负责人看得到。"""
    return await board.every()


@router.post("/services", response_model=ServiceDetailOut, status_code=201)
async def connect_service(
    body: ConnectIn,
    operator: ManagerDep,
    onboarding: OnboardingDep,
    board: BoardDep,
    session: SessionDep,
) -> ServiceDetailOut:
    """接入的第一步：连接成功就存成草稿，里面是读取到的全部工具。

    连不上返回 CONNECT_FAILED，details 里是原因、怎么处理；需要凭据的带着是哪种，填好再来一次。"""
    row = await onboarding.start(
        Where(body.kind, body.address, body.base_url, file_of(body.file)),
        credential_of(body.kind, body.credential),
        actor=operator.uid,
    )
    await session.commit()
    return await board.one(row.name)


@router.get("/services/{name}", response_model=ServiceDetailOut)
async def get_service(name: str, board: BoardDep) -> ServiceDetailOut:
    return await board.one(name)


@router.patch("/services/{name}", response_model=ServiceDetailOut)
async def update_service(
    name: str,
    body: ServicePatch,
    operator: ManagerDep,
    catalog: CatalogDep,
    board: BoardDep,
    session: SessionDep,
) -> ServiceDetailOut:
    changes = body.model_dump(exclude_none=True)
    if not changes.get("display_name", "-").strip():
        raise Invalid(t("service.displayNameRequired"))
    row = await catalog.update(name, changes, actor=operator.uid)
    await session.commit()
    return await board.one(row.name)


@router.delete("/services/{name}")
async def discard_draft(
    name: str, operator: ManagerDep, onboarding: OnboardingDep, session: SessionDep
) -> dict[str, bool]:
    """只能删除草稿：启用过的服务停用就行，设置都还在。"""
    await onboarding.discard(name, actor=operator.uid)
    await session.commit()
    return {"deleted": True}


@router.put("/services/{name}/connection", response_model=ServiceDetailOut)
async def move_service(
    name: str,
    body: MoveIn,
    operator: ManagerDep,
    catalog: CatalogDep,
    onboarding: OnboardingDep,
    board: BoardDep,
    session: SessionDep,
) -> ServiceDetailOut:
    kind = ServiceKind((await catalog.editable(name)).kind)
    where = Where(kind, body.address, body.base_url, file_of(body.file))
    await onboarding.move(name, where, actor=operator.uid)
    await session.commit()
    return await board.one(name)


@router.put("/services/{name}/credential", response_model=ServiceDetailOut)
async def swap_credential(
    name: str,
    body: CredentialIn,
    operator: ManagerDep,
    catalog: CatalogDep,
    onboarding: OnboardingDep,
    board: BoardDep,
    session: SessionDep,
) -> ServiceDetailOut:
    """先用新的凭据连一次，连接成功才替换；连接失败的服务跟着恢复。"""
    kind = ServiceKind((await catalog.editable(name)).kind)
    credential = credential_of(kind, body) or UpstreamCredential.of(None, None)
    await onboarding.swap_credential(name, credential, actor=operator.uid)
    await session.commit()
    return await board.one(name)


@router.post("/services/{name}/enable", response_model=ServiceDetailOut)
async def enable_service(
    name: str,
    operator: ManagerDep,
    onboarding: OnboardingDep,
    board: BoardDep,
    session: SessionDep,
) -> ServiceDetailOut:
    await onboarding.enable(name, actor=operator.uid)
    await session.commit()
    return await board.one(name)


@router.post("/services/{name}/disable", response_model=ServiceDetailOut)
async def disable_service(
    name: str, operator: ManagerDep, catalog: CatalogDep, board: BoardDep, session: SessionDep
) -> ServiceDetailOut:
    await catalog.set_enabled(name, False, actor=operator.uid)
    await session.commit()
    return await board.one(name)


@router.post("/services/{name}/refresh", response_model=ServiceDetailOut)
async def refresh_service(
    name: str, operator: ManagerDep, catalog: CatalogDep, board: BoardDep, session: SessionDep
) -> ServiceDetailOut:
    """立即从 MCP 服务同步一次工具。连不上时沿用原来的，原因在 failing 里。"""
    await catalog.refresh(await catalog.editable(name), manual=True)
    await session.commit()
    return await board.one(name)


@router.post("/services/{name}/test", response_model=ServiceDetailOut)
async def test_connection(
    name: str, operator: ManagerDep, catalog: CatalogDep, board: BoardDep, session: SessionDep
) -> ServiceDetailOut:
    """按保存的地址和凭据连接一次。成功时连接失败的状态跟着清掉，失败返回 CONNECT_FAILED。"""
    failure = await catalog.check(name)
    await session.commit()
    if failure is not None:
        raise failure
    return await board.one(name)


@router.post("/services/{name}/acknowledge", response_model=ServiceDetailOut)
async def acknowledge_news(
    name: str, operator: ManagerDep, catalog: CatalogDep, board: BoardDep, session: SessionDep
) -> ServiceDetailOut:
    """「知道了」：同步带来的变化不再提示。"""
    await catalog.acknowledge(name)
    await session.commit()
    return await board.one(name)


@router.post("/services/{name}/rediscover", response_model=DiscoveredOut)
async def rediscover(
    name: str, body: RediscoverIn, operator: ManagerDep, catalog: CatalogDep
) -> DiscoveredOut:
    """重新读取接口文档或 gRPC 服务，列出全部接口，exists 为真的已经添加过。"""
    row = await catalog.editable(name)
    found = await catalog.rediscover(row, file=file_of(body.file))
    existing = {tool.name for tool in await catalog.tools(row, include_removed=True)}
    return discovered_out(found, existing)


@router.post("/services/{name}/import", response_model=ServiceDetailOut)
async def import_tools(
    name: str,
    body: ImportIn,
    operator: ManagerDep,
    catalog: CatalogDep,
    board: BoardDep,
    session: SessionDep,
) -> ServiceDetailOut:
    await catalog.reimport(name, body.selected, file=file_of(body.file), actor=operator.uid)
    await session.commit()
    return await board.one(name)


@router.post("/services/{name}/tools", response_model=ToolOut, status_code=201)
async def add_tool(
    name: str, body: ToolIn, operator: ManagerDep, catalog: CatalogDep, session: SessionDep
) -> ToolOut:
    new = NewTool(body.name, body.description, body.effect, body.mapping)
    [tool] = await catalog.add_tools(name, [new], actor=operator.uid)
    await session.commit()
    return tool_out(tool)


@router.put("/services/{name}/descriptions", response_model=ServiceDetailOut)
async def describe_service(
    name: str,
    body: DescribeIn,
    operator: ManagerDep,
    catalog: CatalogDep,
    board: BoardDep,
    session: SessionDep,
) -> ServiceDetailOut:
    await catalog.describe(name, body.description, body.scenes, actor=operator.uid)
    await session.commit()
    return await board.one(name)


@router.post("/services/{name}/tools/status", response_model=ServiceDetailOut)
async def switch_tools(
    name: str,
    body: ToolSwitchIn,
    operator: ManagerDep,
    catalog: CatalogDep,
    board: BoardDep,
    session: SessionDep,
) -> ServiceDetailOut:
    await catalog.switch_tools(name, body.tools, active=body.active, actor=operator.uid)
    await session.commit()
    return await board.one(name)


@router.patch("/services/{name}/tools/{tool}", response_model=ToolOut)
async def update_tool(
    name: str,
    tool: str,
    body: ToolPatch,
    operator: ManagerDep,
    catalog: CatalogDep,
    session: SessionDep,
) -> ToolOut:
    change = ToolChange(body.description, body.effect, body.mapping)
    row = await catalog.edit_tool(name, tool, change, actor=operator.uid)
    await session.commit()
    return tool_out(row)


@router.delete("/services/{name}/tools/{tool}")
async def delete_tool(
    name: str, tool: str, operator: ManagerDep, catalog: CatalogDep, session: SessionDep
) -> dict[str, bool]:
    await catalog.delete_tool(name, tool, actor=operator.uid)
    await session.commit()
    return {"deleted": True}


@router.post("/services/{name}/tools/{tool}/call", response_model=TryOut)
async def try_tool(
    name: str,
    tool: str,
    body: TryIn,
    operator: ManagerDep,
    catalog: CatalogDep,
    invocation: InvocationDep,
    session: SessionDep,
) -> TryOut:
    """试用：不需要 Key，草稿、没有启用的工具也能试。会真的执行，每次都留下记录。"""
    service = await catalog.editable(name)
    if not isinstance(service, McpService):
        raise Forbidden(t("service.platformOnly", name=name))
    await session.commit()
    began = time.monotonic()
    result, error = None, None
    with _tracer.start_as_current_span(f"try {name}/{tool}") as span:
        try:
            result = await invocation.try_out(service, tool, body.arguments, by=operator.uid)
        except Rejection as r:
            error = RpcErrorOut(**r.error(name))
    return TryOut(
        result=result,
        error=error,
        elapsed_ms=round((time.monotonic() - began) * 1000),
        trace_id=format(span.get_span_context().trace_id, "032x"),
    )
