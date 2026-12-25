"""给应用（Atlas）的内部接口。网关（nginx）一律 404，内网免令牌。

    GET    /internal/metadata?names              服务、工具定义（Atlas 缓存，装配时不连网）。
                          不给 names = 本租户的全部（智能体配置里能选的）；给了 names = 这几个，
                          平台服务也算（业务应用建会话时附带的）
    POST   /internal/client-keys                 申请智能体 Key（按类型 + 编码幂等）
    GET    /internal/client-keys?client_type&client_code
                          状态、Key 原文（正常时）、这把 Key 此刻能用的服务和工具
    PATCH  /internal/client-keys                 改名（智能体改名时同步）
    DELETE /internal/client-keys?client_type&client_code
                                                 删除（智能体删除时）：用户中心里的主体一并停用
    PUT    /internal/services/{name}             开通新租户时替租户登记服务（Atlas 按它的配置
                                                 setup.mcp_services）；已有就跳过，不改它

★ 只有客户端类型的所属应用能调（keys/policy.py，按请求头 X-Caller-App）；登记服务只认
  系统参数 provision.apps 里的应用。
★ 「能用的服务和工具」和数据面判权用同一份缓存：编辑器里看到的和运行时一致。
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query

from ..access.authorization import Authorization
from ..access.identity import use_outbound
from ..catalog.provision import add_service
from ..catalog.service import ServiceCatalog
from ..db.models import ApiKey, KeyStatus
from ..errors import Forbidden, Invalid, NotFound
from ..keys.service import ApiKeys
from ..settings import get_settings
from .deps import AuthzDep, CatalogDep, KeysDep, PolicyDep, SessionDep, verified_tenant
from .schemas import (
    InternalClientKeyIn,
    InternalClientKeyOut,
    MetadataOut,
    ProvisionIn,
    ProvisionOut,
    UsableServiceOut,
)
from .views import metadata_out

# ★ 应用替自己的租户调：同样先核对、进入租户（deps.verified_tenant）
router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(verified_tenant)])

#: 缺了按「未知应用」处理（403），不回 422
CallerApp = Annotated[str, Header(alias="X-Caller-App")]


@router.get("/metadata", response_model=MetadataOut)
async def metadata(
    catalog: CatalogDep,
    names: str | None = Query(
        default=None, description="逗号分隔，平台服务也查；缺省 = 本租户的全部服务"
    ),
) -> MetadataOut:
    if names is None:
        services = await catalog.list()
    else:
        wanted = sorted({n.strip() for n in names.split(",") if n.strip()})
        services = list((await catalog.named(wanted)).values())
    tools = await catalog.tools_of(services, include_removed=True)
    return MetadataOut(services=[metadata_out(s, tools[s.uuid]) for s in services])


async def _view(
    key: ApiKey, keys: ApiKeys, catalog: ServiceCatalog, authz: Authorization
) -> InternalClientKeyOut:
    """Key 原文，加上此刻能用的服务和工具：API Key、授权、服务目录三者拼起来。"""
    out = InternalClientKeyOut(
        client_type=str(key.client_type),
        client_code=str(key.client_code),
        name=key.name,
        key_uid=key.subject_uid,
        status=KeyStatus(key.status),
    )
    if out.status is not KeyStatus.ACTIVE:
        return out
    # ★ 和数据面一样：查 Key 的权限时 X-Auth-Uid = Key 的主体。
    #   用户中心不可用、缓存又过期时抛 Unavailable（503）：Atlas 当作这一轮 MCP 不可用
    subject = str(key.subject_uid)
    use_outbound({"X-Uid": subject, "X-Auth-Uid": subject})
    granted = await authz.access_of(subject)
    servers: list[UsableServiceOut] = []
    enabled = [s for s in await catalog.list() if s.status == "enabled"]
    all_tools = await catalog.tools_of(enabled)
    for svc in enabled:
        tools = [t.name for t in all_tools[svc.uuid] if t.callable()]
        if svc.visibility == "private":
            if not granted.touches(svc.name):
                continue
            tools = [t for t in tools if granted.allows(svc.name, t)]
        # ★ 工具可以是空的（都被停用了）：服务照样列出，Atlas 据此说「工具不可用」而不是「没授权」
        servers.append(UsableServiceOut(name=svc.name, tools=tools))
    out.key, out.servers = await keys.reveal(key), servers
    return out


async def _find(keys: ApiKeys, client_type: str, client_code: str) -> ApiKey:
    key = await keys.client_key(client_type, client_code)
    if key is None:
        raise NotFound(
            f"客户端 {client_type}:{client_code} 还没有 Key", code="CLIENT_KEY_NOT_FOUND"
        )
    return key


@router.post("/client-keys", response_model=InternalClientKeyOut)
async def create_client_key(
    body: InternalClientKeyIn,
    keys: KeysDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    policy: PolicyDep,
    session: SessionDep,
    caller: CallerApp = "",
) -> InternalClientKeyOut:
    policy.require(body.client_type, caller)
    found = await keys.client_key(body.client_type, body.client_code)
    if found is None and body.owner_uid is None:
        raise Invalid("创建时要给 owner_uid（用户中心主体的负责人）")
    key, _ = await keys.ensure_client(
        client_type=body.client_type,
        client_code=body.client_code,
        name=body.name.strip(),
        owner=str(body.owner_uid),
        actor=f"app:{caller}",
    )
    await session.commit()
    return await _view(key, keys, catalog, authz)


@router.get("/client-keys", response_model=InternalClientKeyOut)
async def get_client_key(
    keys: KeysDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    policy: PolicyDep,
    client_type: str = Query(min_length=1),
    client_code: str = Query(min_length=1),
    caller: CallerApp = "",
) -> InternalClientKeyOut:
    policy.require(client_type, caller)
    return await _view(await _find(keys, client_type, client_code), keys, catalog, authz)


@router.patch("/client-keys", response_model=InternalClientKeyOut)
async def rename_client_key(
    body: InternalClientKeyIn,
    keys: KeysDep,
    catalog: CatalogDep,
    authz: AuthzDep,
    policy: PolicyDep,
    session: SessionDep,
    caller: CallerApp = "",
) -> InternalClientKeyOut:
    policy.require(body.client_type, caller)
    key = await _find(keys, body.client_type, body.client_code)
    await keys.rename(key, body.name.strip())
    await session.commit()
    return await _view(key, keys, catalog, authz)


@router.delete("/client-keys")
async def delete_client_key(
    keys: KeysDep,
    policy: PolicyDep,
    session: SessionDep,
    client_type: str = Query(min_length=1),
    client_code: str = Query(min_length=1),
    caller: CallerApp = "",
) -> dict[str, bool]:
    policy.require(client_type, caller)
    key = await keys.client_key(client_type, client_code)
    if key is None:
        return {"deleted": False}
    await keys.delete(key, actor=f"app:{caller}")
    await session.commit()
    return {"deleted": True}


@router.put("/services/{name}", response_model=ProvisionOut)
async def provision_service(
    name: str,
    body: ProvisionIn,
    catalog: CatalogDep,
    session: SessionDep,
    caller: CallerApp = "",
) -> ProvisionOut:
    """开通新租户时替租户登记一个服务（登记文件的格式），owner 成为所有者。已有同名的（租户自己的
    或平台服务）就跳过，不改它：开通可以重做。"""
    if caller not in get_settings().provision_apps:
        raise Forbidden(f"应用 {caller or '（未知）'} 不能替租户登记 MCP 服务")
    if body.service.name != name:
        raise Invalid("路径里的服务名和登记内容里的不一致")
    spec = body.service.model_dump()
    spec["credential"] = body.service.credential.model_dump(exclude_none=True)
    row = await add_service(catalog, spec, owner=str(body.owner_uid))
    await session.commit()
    return ProvisionOut(name=name, created=row is not None)
