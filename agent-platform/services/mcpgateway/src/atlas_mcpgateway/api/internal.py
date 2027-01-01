from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query

from ..access.authorization import Authorization
from ..access.identity import use_outbound
from ..catalog.provision import add_service
from ..catalog.service import ServiceCatalog
from ..db.models import ApiKey, KeyStatus
from ..errors import Forbidden, Invalid, NotFound
from ..i18n import t
from ..keys.service import ApiKeys
from ..settings import get_settings
from .deps import AuthzDep, CatalogDep, KeysDep, PolicyDep, SessionDep, verified_tenant
from .schemas import (
    ClientHoldersIn,
    ClientHoldersOut,
    InternalClientKeyIn,
    InternalClientKeyOut,
    MetadataOut,
    ProvisionIn,
    ProvisionOut,
    UsableServiceOut,
)
from .views import metadata_out

router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(verified_tenant)])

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
    out = InternalClientKeyOut(
        client_type=str(key.client_type),
        client_code=str(key.client_code),
        name=key.name,
        key_uid=key.uuid,
        status=KeyStatus(key.status),
    )
    if out.status is not KeyStatus.ACTIVE:
        return out
    use_outbound(None)
    granted = (await authz.accesses([key]))[key.uuid]
    servers: list[UsableServiceOut] = []
    enabled = [s for s in await catalog.list() if s.status == "enabled"]
    all_tools = await catalog.tools_of(enabled)
    for svc in enabled:
        tools = [t.name for t in all_tools[svc.uuid] if t.callable()]
        if svc.visibility == "private":
            if not granted.touches(svc.name):
                continue
            tools = [t for t in tools if granted.allows(svc.name, t)]
        servers.append(UsableServiceOut(name=svc.name, tools=tools))
    out.key, out.servers = await keys.reveal(key), servers
    return out


async def _find(keys: ApiKeys, client_type: str, client_code: str) -> ApiKey:
    key = await keys.client_key(client_type, client_code)
    if key is None:
        raise NotFound(
            t("key.clientNoKey", client_type=client_type, client_code=client_code),
            code="CLIENT_KEY_NOT_FOUND",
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
    key, _ = await keys.ensure_client(
        client_type=body.client_type,
        client_code=body.client_code,
        name=body.name.strip(),
        holder=body.holder_uid,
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


@router.put("/client-keys/holders", response_model=ClientHoldersOut)
async def bind_client_keys(
    body: ClientHoldersIn,
    keys: KeysDep,
    policy: PolicyDep,
    session: SessionDep,
    caller: CallerApp = "",
) -> ClientHoldersOut:
    """给已有的 Key 补上绑定。只补空着的：已经绑了别人的不改，在 bound_to_other 里报回来；
    还没有 Key 的在 without_key 里。"""
    policy.require(body.client_type, caller)
    done = await keys.bind_clients(body.client_type, body.holders, actor=f"app:{caller}")
    await session.commit()
    return ClientHoldersOut(
        bound=done.bound,
        without_key=list(done.without_key),
        bound_to_other=list(done.bound_to_other),
    )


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
        raise Forbidden(t("service.appCannotRegister", caller=caller or t("app.unknown")))
    if body.service.name != name:
        raise Invalid(t("service.pathMismatch"))
    spec = body.service.model_dump()
    spec["credential"] = body.service.credential.model_dump(exclude_none=True)
    row = await add_service(catalog, spec, owner=str(body.owner_uid))
    await session.commit()
    return ProvisionOut(name=name, created=row is not None)
