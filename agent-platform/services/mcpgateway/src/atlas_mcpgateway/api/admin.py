from __future__ import annotations

import base64
from collections.abc import Sequence
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from opentelemetry import trace

from ..access.authorization import Authorization, Operator
from ..access.holder import HolderCheck
from ..access.key_access import KeyAccess
from ..access.scopes import GrantScope, ScopeChange
from ..catalog.service import NewTool, ServiceCatalog
from ..db.models import AnyService, ApiKey, KeyStatus, KeyType
from ..errors import Conflict, Forbidden, Invalid, NotFound, Unavailable
from ..i18n import t
from ..invocation.rejection import Rejection
from ..keys.service import ApiKeys
from ..upstream import UpstreamUnavailable
from .deps import (
    AuthzDep,
    CatalogDep,
    HoldersDep,
    InvocationDep,
    KeysDep,
    ManagerDep,
    OperatorDep,
    PolicyDep,
    SessionDep,
    SettingsDep,
    verified_tenant,
)
from .schemas import (
    ClientKeyIn,
    ClientTypeOut,
    ConnectionIn,
    CredentialIn,
    DiscoveredOut,
    DiscoverIn,
    GrantIn,
    ImportIn,
    KeyGrantsIn,
    KeyOut,
    KeyPageOut,
    KeyRefOut,
    KeySecretOut,
    MeOut,
    OwnerIn,
    OwnerOut,
    PersonOut,
    RediscoverIn,
    RpcErrorOut,
    ServerGrantsOut,
    ServiceDetailOut,
    ServiceIn,
    ServiceOut,
    ServicePatch,
    ServiceScopeOut,
    TestOut,
    ToolBriefOut,
    ToolIn,
    ToolOut,
    ToolPatch,
    TryIn,
    TryOut,
)
from .views import (
    discovered_out,
    key_grant_out,
    key_out,
    key_ref,
    my_access,
    scopes_of,
    service_detail,
    service_out,
    tool_brief,
    tool_out,
)

router = APIRouter(prefix="/api/v1", tags=["admin"], dependencies=[Depends(verified_tenant)])
_tracer = trace.get_tracer("atlas_mcpgateway")

KeyTypeQuery = Annotated[KeyType | None, Query()]
KeyStatusQuery = Annotated[KeyStatus | None, Query()]


def _uid(operator: Operator) -> UUID | None:
    try:
        return UUID(operator.uid)
    except ValueError:
        return None


def _own(key: ApiKey, operator: Operator) -> bool:
    return key.key_type == "user" and key.user_uuid == _uid(operator)


def _credential(body: CredentialIn) -> tuple[dict[str, Any], str | None]:
    raw = body.model_dump(exclude={"secret"})
    return raw, (body.secret or "").strip() or None


def _descriptor(raw: str | None) -> bytes | None:
    if not raw:
        return None
    try:
        return base64.b64decode(raw, validate=True)
    except ValueError as exc:
        raise Invalid(t("grpc.descriptorNotBase64")) from exc


async def _accesses(authz: Authorization, keys: Sequence[ApiKey]) -> dict[UUID, KeyAccess]:
    try:
        return await authz.accesses(keys)
    except Unavailable:
        return await authz.accesses([k for k in keys if k.moved])


class _Viewer:
    def __init__(self, operator: Operator, key: ApiKey | None, access: KeyAccess | None) -> None:
        self.operator, self.key, self.access = operator, key, access

    @classmethod
    async def load(cls, operator: Operator, authz: Authorization, keys: ApiKeys) -> _Viewer:
        operator = await authz.with_ownership(operator)
        uid = _uid(operator)
        key = await keys.user_key(uid) if uid is not None else None
        access = (await _accesses(authz, [key])).get(key.uuid) if key else None
        return cls(operator, key, access)

    def owner(self, svc: AnyService) -> bool:
        return self.operator.can_assign(svc.name)

    def my(self, svc: AnyService) -> Any:
        return my_access(
            svc, owner=self.owner(svc), access=self.access, has_key=self.key is not None
        )

    def sees(self, svc: AnyService) -> bool:
        if self.operator.can_manage or self.owner(svc):
            return True
        if svc.status != "enabled":
            return False
        return svc.visibility == "public" or self.my(svc).scope in ("all", "tools")


@router.get("/me")
async def me(operator: OperatorDep, authz: AuthzDep, keys: KeysDep, settings: SettingsDep) -> MeOut:
    op = await authz.with_ownership(operator)
    uid = _uid(op)
    return MeOut(
        uid=op.uid,
        can_manage=op.can_manage,
        owned_services=sorted(op.owned or ()),
        owns_all=op.owns_all,
        has_key=uid is not None and await keys.user_key(uid) is not None,
        public_url=settings.public_url.rstrip("/") or None,
    )


@router.get("/services", response_model=list[ServiceOut])
async def list_services(
    operator: OperatorDep, catalog: CatalogDep, authz: AuthzDep, keys: KeysDep
) -> list[ServiceOut]:
    viewer = await _Viewer.load(operator, authz, keys)
    mine = [svc for svc in await catalog.list() if viewer.sees(svc)]
    platform = await catalog.platform_services()
    tools = await catalog.tools_of([*mine, *platform])
    return [
        *(service_out(svc, tools[svc.uuid], viewer.my(svc)) for svc in mine),
        *(service_out(svc, tools[svc.uuid]) for svc in platform),
    ]


@router.get("/service-tools", response_model=dict[str, list[ToolBriefOut]])
async def service_tools(
    operator: OperatorDep, catalog: CatalogDep, authz: AuthzDep, keys: KeysDep
) -> dict[str, list[ToolBriefOut]]:
    """{服务名: 工具}：我看得到的私有服务。给一把 Key 配多个服务时选工具用，一次给全。"""
    viewer = await _Viewer.load(operator, authz, keys)
    services = [s for s in await catalog.list() if s.visibility == "private" and viewer.sees(s)]
    tools = await catalog.tools_of(services)
    return {s.name: [tool_brief(t) for t in tools[s.uuid]] for s in services}


@router.post("/discover", response_model=DiscoveredOut)
async def discover(body: DiscoverIn, operator: ManagerDep, catalog: CatalogDep) -> DiscoveredOut:
    raw, secret = _credential(body.credential)
    preview = await catalog.discover(
        kind=body.kind,
        connection=body.connection,
        credential=raw,
        secret=secret,
        descriptor=_descriptor(body.descriptor),
    )
    return discovered_out(preview)


@router.post("/services", response_model=ServiceDetailOut, status_code=201)
async def create_service(
    body: ServiceIn, operator: ManagerDep, catalog: CatalogDep, session: SessionDep
) -> ServiceDetailOut:
    raw, secret = _credential(body.credential)
    row = await catalog.register(
        kind=body.kind,
        name=body.name,
        display_name=body.display_name or body.name,
        description=body.description,
        visibility=body.visibility,
        connection=body.connection,
        credential=raw,
        secret=secret,
        pass_identity=body.pass_identity,
        selected=body.selected,
        descriptor=_descriptor(body.descriptor),
        actor=operator.uid,
    )
    await session.commit()
    return service_detail(
        row,
        await catalog.tools(row, include_removed=True),
        my=my_access(row, owner=True, access=None, has_key=True),
        can_manage=True,
        can_assign=True,
    )


async def _detail(
    name: str, operator: Operator, catalog: ServiceCatalog, authz: Authorization, keys: ApiKeys
) -> ServiceDetailOut:
    row = await catalog.get(name)
    viewer = await _Viewer.load(operator, authz, keys)
    if not viewer.sees(row):
        raise NotFound(t("service.missing", name=name), service=name)
    return service_detail(
        row,
        await catalog.tools(row, include_removed=True),
        my=viewer.my(row),
        can_manage=operator.can_manage,
        can_assign=viewer.owner(row),
    )


@router.get("/services/{name}", response_model=ServiceDetailOut)
async def get_service(
    name: str, operator: OperatorDep, catalog: CatalogDep, authz: AuthzDep, keys: KeysDep
) -> ServiceDetailOut:
    return await _detail(name, operator, catalog, authz, keys)


@router.patch("/services/{name}", response_model=ServiceDetailOut)
async def update_service(
    name: str,
    body: ServicePatch,
    operator: ManagerDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServiceDetailOut:
    changes = body.model_dump(exclude_unset=True)
    if "display_name" in changes and not (changes["display_name"] or "").strip():
        raise Invalid(t("service.displayNameRequired"))
    await catalog.update(name, changes, actor=operator.uid)
    await session.commit()
    return await _detail(name, operator, catalog, authz, keys)


@router.put("/services/{name}/connection", response_model=ServiceDetailOut)
async def update_connection(
    name: str,
    body: ConnectionIn,
    operator: ManagerDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServiceDetailOut:
    await catalog.change_connection(
        name, body.connection, pass_identity=body.pass_identity, actor=operator.uid
    )
    await session.commit()
    return await _detail(name, operator, catalog, authz, keys)


@router.put("/services/{name}/credential", response_model=ServiceDetailOut)
async def update_credential(
    name: str,
    body: CredentialIn,
    operator: ManagerDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServiceDetailOut:
    raw, secret = _credential(body)
    await catalog.change_credential(name, raw, secret, actor=operator.uid)
    await session.commit()
    return await _detail(name, operator, catalog, authz, keys)


async def _service_action(
    name: str,
    action: str,
    operator: Operator,
    catalog: ServiceCatalog,
    authz: Authorization,
    keys: ApiKeys,
    session: Any,
) -> ServiceDetailOut:
    if action == "refresh":
        await catalog.refresh(await catalog.get(name), manual=True)
    else:
        await catalog.set_enabled(name, action == "enable", actor=operator.uid)
    await session.commit()
    return await _detail(name, operator, catalog, authz, keys)


@router.post("/services/{name}/enable", response_model=ServiceDetailOut)
async def enable_service(
    name: str,
    operator: ManagerDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServiceDetailOut:
    return await _service_action(name, "enable", operator, catalog, authz, keys, session)


@router.post("/services/{name}/disable", response_model=ServiceDetailOut)
async def disable_service(
    name: str,
    operator: ManagerDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServiceDetailOut:
    return await _service_action(name, "disable", operator, catalog, authz, keys, session)


@router.post("/services/{name}/refresh", response_model=ServiceDetailOut)
async def refresh_service(
    name: str,
    operator: ManagerDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServiceDetailOut:
    return await _service_action(name, "refresh", operator, catalog, authz, keys, session)


@router.post("/services/{name}/test", response_model=TestOut)
async def test_service(name: str, operator: ManagerDep, catalog: CatalogDep) -> TestOut:
    """测试连接：按保存的连接和凭据发现一次工具（不写库）。"""
    row = await catalog.get(name)
    if row.kind == "rest" and not row.connection.get("spec_url"):
        try:
            status = await catalog.upstream.probe(row.connection["base_url"])
        except UpstreamUnavailable as exc:
            return TestOut(ok=False, detail=t("test.unreachable", exc=exc))
        return TestOut(ok=True, detail=t("test.reachable", status=status))
    try:
        preview = await catalog.preview_of(row)
    except Invalid as exc:
        return TestOut(ok=False, detail=exc.message)
    found = preview.found
    count = len(preview.definitions or found.operations or found.methods)
    return TestOut(ok=True, detail=t("test.found", count=count))


@router.post("/services/{name}/rediscover", response_model=DiscoveredOut)
async def rediscover(
    name: str, body: RediscoverIn, operator: ManagerDep, catalog: CatalogDep
) -> DiscoveredOut:
    row = await catalog.get(name)
    if row.kind == "mcp":
        raise Invalid(t("service.useRefresh"))
    preview = await catalog.preview_of(row, descriptor=_descriptor(body.descriptor))
    existing = {t.name for t in await catalog.tools(row, include_removed=True)}
    return discovered_out(preview, existing=existing)


@router.post("/services/{name}/import", response_model=list[str])
async def import_tools(
    name: str, body: ImportIn, operator: ManagerDep, catalog: CatalogDep, session: SessionDep
) -> list[str]:
    added = await catalog.reimport(
        name, body.selected, descriptor=_descriptor(body.descriptor), actor=operator.uid
    )
    await session.commit()
    return added


@router.post("/services/{name}/tools", response_model=ToolOut, status_code=201)
async def add_tool(
    name: str, body: ToolIn, operator: ManagerDep, catalog: CatalogDep, session: SessionDep
) -> ToolOut:
    [tool] = await catalog.add_tools(
        name,
        [NewTool(body.name, body.description, body.effect, body.mapping)],
        actor=operator.uid,
    )
    await session.commit()
    return tool_out(name, tool)


@router.patch("/services/{name}/tools/{tool}", response_model=ToolOut)
async def update_tool(
    name: str,
    tool: str,
    body: ToolPatch,
    operator: ManagerDep,
    catalog: CatalogDep,
    session: SessionDep,
) -> ToolOut:
    row = await catalog.edit_tool(
        name,
        tool,
        description=body.description,
        effect=body.effect,
        mapping=body.mapping,
        actor=operator.uid,
    )
    await session.commit()
    return tool_out(name, row)


@router.delete("/services/{name}/tools/{tool}")
async def delete_tool(
    name: str, tool: str, operator: ManagerDep, catalog: CatalogDep, session: SessionDep
) -> dict[str, bool]:
    await catalog.delete_tool(name, tool, actor=operator.uid)
    await session.commit()
    return {"deleted": True}


@router.post("/services/{name}/tools/{tool}/enable", response_model=ToolOut)
async def enable_tool(
    name: str, tool: str, operator: ManagerDep, catalog: CatalogDep, session: SessionDep
) -> ToolOut:
    row = await catalog.set_tool_status(name, tool, active=True, actor=operator.uid)
    await session.commit()
    return tool_out(name, row)


@router.post("/services/{name}/tools/{tool}/disable", response_model=ToolOut)
async def disable_tool(
    name: str, tool: str, operator: ManagerDep, catalog: CatalogDep, session: SessionDep
) -> ToolOut:
    row = await catalog.set_tool_status(name, tool, active=False, actor=operator.uid)
    await session.commit()
    return tool_out(name, row)


@router.post("/services/{name}/tools/{tool}/call", response_model=TryOut)
async def try_call(
    name: str,
    tool: str,
    body: TryIn,
    operator: OperatorDep,
    keys: KeysDep,
    invocation: InvocationDep,
) -> TryOut:
    """试调：和真实调用一样认 Key、看范围、校验参数、调上游。会真的执行有副作用的工具。

    管理员能拿任意一把 Key 试，但试的不是自己的 Key 时，不告诉上游是谁在调用：不能借别人的身份。"""
    key = await keys.get(body.key_id)
    own = _own(key, operator)
    if not operator.can_manage and not own:
        raise Forbidden(t("key.tryOwnOnly"))
    with _tracer.start_as_current_span(f"try {name}/{tool}") as span:
        trace_id = format(span.get_span_context().trace_id, "032x")
        try:
            caller = await invocation.admit(name, None, key=key, as_holder=own)
            result = await invocation.execute(caller, tool, body.arguments)
        except Rejection as r:
            return TryOut(error=RpcErrorOut(**r.error(name)), trace_id=trace_id)
    return TryOut(result=result, trace_id=trace_id)


@router.get("/services/{name}/grants", response_model=ServerGrantsOut)
async def list_grants(
    name: str, operator: OperatorDep, catalog: CatalogDep, authz: AuthzDep, keys: KeysDep
) -> ServerGrantsOut:
    svc = await catalog.get(name)
    await authz.require_viewer(operator, name)
    found = await authz.grants_of(svc)
    by_id = await keys.by_ids([s.key for s in found.keys])
    granted = [(by_id[s.key], s) for s in found.keys if s.key in by_id]
    granted.sort(key=lambda g: (g[0].key_type, g[0].name))
    return ServerGrantsOut(
        owners=[OwnerOut(user_id=e.subject_id, name=e.subject_name) for e in found.owners],
        keys=[key_grant_out(k, s) for k, s in granted],
    )


@router.put("/services/{name}/grants/{key_id}", response_model=ServerGrantsOut)
async def set_grant(
    name: str,
    key_id: UUID,
    body: GrantIn,
    operator: OperatorDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServerGrantsOut:
    svc = await catalog.get(name)
    operator = await authz.require_assign(operator, name)
    key = await keys.get(key_id)
    await authz.set_scopes(
        key, [ScopeChange(svc, body.scope, tuple(body.tools))], operator=operator.uid
    )
    await session.commit()
    return await list_grants(name, operator, catalog, authz, keys)


@router.delete("/services/{name}/grants/{key_id}", response_model=ServerGrantsOut)
async def revoke_grant(
    name: str,
    key_id: UUID,
    operator: OperatorDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServerGrantsOut:
    svc = await catalog.get(name)
    operator = await authz.require_assign(operator, name)
    key = await keys.get(key_id)
    await authz.set_scopes(key, [ScopeChange(svc, GrantScope.NONE)], operator=operator.uid)
    await session.commit()
    return await list_grants(name, operator, catalog, authz, keys)


@router.post("/services/{name}/owners", response_model=ServerGrantsOut)
async def add_owner(
    name: str,
    body: OwnerIn,
    operator: OperatorDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServerGrantsOut:
    svc = await catalog.get(name)
    operator = await authz.require_assign(operator, name)
    await authz.add_owner(svc, str(body.user_id), operator=operator.uid)
    await session.commit()
    return await list_grants(name, operator, catalog, authz, keys)


@router.delete("/services/{name}/owners/{user_id}", response_model=ServerGrantsOut)
async def remove_owner(
    name: str,
    user_id: UUID,
    operator: OperatorDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    keys: KeysDep,
    session: SessionDep,
) -> ServerGrantsOut:
    svc = await catalog.get(name)
    operator = await authz.require_assign(operator, name)
    await authz.remove_owner(svc, str(user_id), operator=operator.uid)
    await session.commit()
    return await list_grants(name, operator, catalog, authz, keys)


@router.get("/users")
async def search_users(
    operator: OperatorDep, authz: AuthzDep, q: str = Query(min_length=1, max_length=50)
) -> list[PersonOut]:
    await authz.require_grantor(operator)
    return [
        PersonOut(id=u["id"], name=u["name"], account=u["account"])
        for u in await authz.search_people(q)
    ]


@router.get("/key-options", response_model=list[KeyRefOut])
async def key_options(
    operator: OperatorDep,
    authz: AuthzDep,
    keys: KeysDep,
    key_type: KeyTypeQuery = None,
    status: KeyStatusQuery = None,
    q: str | None = None,
    client_code: list[str] = Query(
        default_factory=list, max_length=200, description="只要这些客户端编码的：查谁已经有 Key"
    ),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[KeyRefOut]:
    """下拉框里选 Key：匹配的前 limit 把。更多的靠输入关键字缩小，不翻页。"""
    await authz.require_grantor(operator)
    rows, _ = await keys.page(
        key_type=key_type, status=status, q=q, client_codes=client_code, limit=limit
    )
    return [key_ref(k) for k in rows]


async def _described(
    rows: Sequence[ApiKey], catalog: ServiceCatalog, authz: Authorization, holders: HolderCheck
) -> list[KeyOut]:
    services = {s.name: s for s in await catalog.list()}
    found = await _accesses(authz, rows)
    active = await holders.active(rows)
    return [
        key_out(k, scopes_of(found.get(k.uuid), services), holder_active=active.get(k.uuid))
        for k in rows
    ]


async def _my_key(keys: ApiKeys, operator: Operator) -> ApiKey:
    uid = _uid(operator)
    key = await keys.user_key(uid) if uid is not None else None
    if key is None:
        raise NotFound(t("key.noUserKey"))
    return key


@router.get("/keys/me", response_model=KeyOut | None)
async def my_key(
    operator: OperatorDep,
    keys: KeysDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    holders: HoldersDep,
) -> KeyOut | None:
    uid = _uid(operator)
    key = await keys.user_key(uid) if uid is not None else None
    if key is None:
        return None
    return (await _described([key], catalog, authz, holders))[0]


@router.post("/keys/me", response_model=KeySecretOut, status_code=201)
async def apply_key(operator: OperatorDep, keys: KeysDep, session: SessionDep) -> KeySecretOut:
    uid = _uid(operator)
    if uid is None:
        raise Invalid(t("key.notUser"))
    key, secret = await keys.apply(uid, actor=operator.uid)
    await session.commit()
    return KeySecretOut(**key_out(key).model_dump(), secret=secret)


@router.post("/keys/me/reset", response_model=KeySecretOut)
async def reset_my_key(operator: OperatorDep, keys: KeysDep, session: SessionDep) -> KeySecretOut:
    key = await _my_key(keys, operator)
    secret = await keys.reset(key, actor=operator.uid)
    await session.commit()
    return KeySecretOut(**key_out(key).model_dump(), secret=secret)


@router.post("/keys/me/block", response_model=KeyOut)
async def block_my_key(operator: OperatorDep, keys: KeysDep, session: SessionDep) -> KeyOut:
    key = await _my_key(keys, operator)
    await keys.block(key, actor=operator.uid)
    await session.commit()
    return key_out(key)


@router.post("/keys/me/unblock", response_model=KeyOut)
async def unblock_my_key(operator: OperatorDep, keys: KeysDep, session: SessionDep) -> KeyOut:
    key = await _my_key(keys, operator)
    await keys.unblock(key, actor=operator.uid)
    await session.commit()
    return key_out(key)


@router.delete("/keys/me")
async def delete_my_key(
    operator: OperatorDep, keys: KeysDep, session: SessionDep
) -> dict[str, bool]:
    await keys.delete(await _my_key(keys, operator), actor=operator.uid)
    await session.commit()
    return {"deleted": True}


@router.get("/keys", response_model=KeyPageOut)
async def list_keys(
    operator: ManagerDep,
    keys: KeysDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    holders: HoldersDep,
    key_type: KeyTypeQuery = None,
    status: KeyStatusQuery = None,
    q: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> KeyPageOut:
    """新申请的在前，自己的用户 Key 排在最前。"""
    rows, total = await keys.page(
        key_type=key_type,
        status=status,
        q=q,
        mine=_uid(operator),
        limit=limit,
        offset=offset,
    )
    return KeyPageOut(data=await _described(rows, catalog, authz, holders), total=total)


@router.get("/client-types", response_model=list[ClientTypeOut])
async def client_types(_: ManagerDep, policy: PolicyDep) -> list[ClientTypeOut]:
    return [ClientTypeOut(code=c, apps=list(apps)) for c, apps in policy.items()]


@router.post("/client-keys", response_model=KeyOut, status_code=201)
async def create_client_key(
    body: ClientKeyIn,
    operator: ManagerDep,
    keys: KeysDep,
    policy: PolicyDep,
    session: SessionDep,
) -> KeyOut:
    if not policy.known(body.client_type):
        raise Invalid(t("client.typeUnknown", client_type=body.client_type))
    key, created = await keys.ensure_client(
        client_type=body.client_type,
        client_code=body.client_code,
        name=body.name.strip(),
        holder=body.holder_uid,
        actor=operator.uid,
    )
    if not created:
        raise Conflict(
            t("key.clientHasKey", client_type=body.client_type, client_code=body.client_code)
        )
    await session.commit()
    return key_out(key)


async def _key_action(
    key_id: UUID, action: str, operator: Operator, keys: ApiKeys, session: Any
) -> KeyOut:
    key = await keys.get(key_id)
    if action == "reset":
        if key.key_type == "user":
            raise Forbidden(t("key.resetOwnOnly"))
        await keys.reset(key, actor=operator.uid)
    elif action == "block":
        await keys.block(key, actor=operator.uid)
    else:
        await keys.unblock(key, actor=operator.uid)
    await session.commit()
    return key_out(key)


@router.post("/keys/{key_id}/reset", response_model=KeyOut)
async def reset_key(
    key_id: UUID, operator: ManagerDep, keys: KeysDep, session: SessionDep
) -> KeyOut:
    return await _key_action(key_id, "reset", operator, keys, session)


@router.post("/keys/{key_id}/block", response_model=KeyOut)
async def block_key(
    key_id: UUID, operator: ManagerDep, keys: KeysDep, session: SessionDep
) -> KeyOut:
    return await _key_action(key_id, "block", operator, keys, session)


@router.post("/keys/{key_id}/unblock", response_model=KeyOut)
async def unblock_key(
    key_id: UUID, operator: ManagerDep, keys: KeysDep, session: SessionDep
) -> KeyOut:
    return await _key_action(key_id, "unblock", operator, keys, session)


@router.delete("/keys/{key_id}")
async def delete_key(
    key_id: UUID, operator: ManagerDep, keys: KeysDep, session: SessionDep
) -> dict[str, bool]:
    key = await keys.get(key_id)
    if key.key_type == "user":
        raise Forbidden(t("key.deleteOwnOnly"))
    await keys.delete(key, actor=operator.uid)
    await session.commit()
    return {"deleted": True}


async def _visible_key(keys: ApiKeys, key_id: UUID, operator: Operator) -> ApiKey:
    key = await keys.get(key_id)
    if not operator.can_manage and not _own(key, operator):
        raise Forbidden(t("key.viewOwnOnly"))
    return key


@router.get("/keys/{key_id}/grants", response_model=list[ServiceScopeOut])
async def key_grants(
    key_id: UUID,
    operator: OperatorDep,
    keys: KeysDep,
    catalog: CatalogDep,
    authz: AuthzDep,
) -> list[ServiceScopeOut]:
    key = await _visible_key(keys, key_id, operator)
    return await _scopes(key, catalog, authz)


async def _scopes(
    key: ApiKey, catalog: ServiceCatalog, authz: Authorization
) -> list[ServiceScopeOut]:
    services = {s.name: s for s in await catalog.list()}
    return scopes_of((await authz.accesses([key]))[key.uuid], services)


@router.put("/keys/{key_id}/grants", response_model=list[ServiceScopeOut])
async def set_key_grants(
    key_id: UUID,
    body: KeyGrantsIn,
    operator: OperatorDep,
    keys: KeysDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    session: SessionDep,
) -> list[ServiceScopeOut]:
    """分配权限：只改列出来的服务；每个都要是自己能授权的。"""
    key = await keys.get(key_id)
    wanted = {item.service: item for item in body.grants}
    if len(wanted) != len(body.grants):
        raise Invalid(t("grant.serviceRepeated"))
    operator = await authz.require_assign(operator, *wanted)
    services = await catalog.get_many(wanted)
    await authz.set_scopes(
        key,
        [ScopeChange(services[n], i.scope, tuple(i.tools)) for n, i in wanted.items()],
        operator=operator.uid,
    )
    await session.commit()
    return await _scopes(key, catalog, authz)
