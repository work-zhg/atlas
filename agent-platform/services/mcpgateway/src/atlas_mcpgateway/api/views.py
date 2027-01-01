from __future__ import annotations

from ..access.key_access import KeyAccess
from ..access.scopes import GrantScope, KeyScope
from ..catalog.definitions import content_hash, model_name, read_only, schema_from_params
from ..catalog.service import Preview
from ..db.models import AnyService, AnyTool, ApiKey, KeyStatus
from ..i18n import t
from ..keys.secret import KeySecret
from ..upstream import grpc as grpc_up
from ..upstream import rest as rest_up
from ..upstream.credentials import hint
from ..upstream.kinds import ServiceKind
from .schemas import (
    CredentialOut,
    DiscoveredOut,
    DiscoveredToolOut,
    KeyGrantOut,
    KeyOut,
    KeyRefOut,
    MetadataServiceOut,
    MetadataToolOut,
    MyAccessOut,
    ServiceDetailOut,
    ServiceOut,
    ServiceScopeOut,
    ToolBriefOut,
    ToolOut,
)

DISABLED_ISSUE = t("tool.disabledByAdmin")


def credential_out(svc: AnyService) -> CredentialOut:
    return CredentialOut.model_validate(
        {"type": "none", **(svc.credential or {}), "hint": hint(svc.credential_tail)}
    )


def my_access(
    svc: AnyService, *, owner: bool, access: KeyAccess | None, has_key: bool
) -> MyAccessOut:
    if svc.visibility == "public":
        return MyAccessOut(owner=owner, scope="public")
    if not has_key:
        return MyAccessOut(owner=owner, scope="no_key")
    if access is None:
        return MyAccessOut(owner=owner, scope="none")
    if svc.name in access.servers:
        return MyAccessOut(owner=owner, scope="all")
    tools = sorted(access.tools_of(svc.name))
    return MyAccessOut(owner=owner, scope="tools" if tools else "none", tools=tools)


def service_out(svc: AnyService, tools: list[AnyTool], my: MyAccessOut | None = None) -> ServiceOut:
    current = [t for t in tools if t.removed_at is None]
    return ServiceOut(
        name=svc.name,
        display_name=svc.display_name,
        description=svc.description,
        kind=ServiceKind(svc.kind),
        visibility=svc.visibility,
        enabled=svc.status == "enabled",
        connection=dict(svc.connection or {}),
        credential=credential_out(svc),
        pass_identity=svc.pass_identity,
        created_by=svc.created_by,
        created_at=svc.created_at,
        updated_at=svc.updated_at,
        fetched_at=svc.fetched_at,
        fetch_error=svc.fetch_problem,
        changed_at=svc.changed_at,
        tool_count=len(current),
        active_tool_count=sum(1 for t in current if t.callable()),
        my=my or MyAccessOut(),
        platform=svc.platform,
    )


def tool_out(service: str, t: AnyTool) -> ToolOut:
    return ToolOut(
        name=t.name,
        model_name=model_name(service, t.name),
        description=t.description,
        input_schema=t.input_schema,
        annotations=t.annotations,
        effect=t.effect,
        mapping=t.mapping,
        status=t.status,
        issues=list(t.issues),
        digest=t.digest,
        changed_at=t.changed_at,
        previous=t.previous,
        callable=t.callable(),
    )


def tool_brief(t: AnyTool) -> ToolBriefOut:
    return ToolBriefOut(name=t.name, description=t.description, effect=t.effect, status=t.status)


def service_detail(
    svc: AnyService,
    tools: list[AnyTool],
    *,
    my: MyAccessOut,
    can_manage: bool,
    can_assign: bool,
) -> ServiceDetailOut:
    current = [t for t in tools if t.removed_at is None]
    return ServiceDetailOut(
        **service_out(svc, tools, my).model_dump(),
        tools=[tool_out(svc.name, t) for t in current],
        removed_tools=sorted(t.name for t in tools if t.removed_at is not None),
        can_manage=can_manage and not svc.platform,
        can_assign=can_assign and not svc.platform,
    )


def discovered_out(preview: Preview, *, existing: set[str] | None = None) -> DiscoveredOut:
    existing = existing or set()
    found = preview.found
    items: list[DiscoveredToolOut] = []
    if found.kind == "mcp":
        items = [
            DiscoveredToolOut(
                key=d.name,
                name=d.name,
                label=d.name,
                description=d.description,
                effect=d.effect,
                input_schema=d.input_schema,
                issues=list(d.issues),
                exists=d.name in existing,
            )
            for d in preview.definitions
        ]
    elif found.kind == "rest":
        items = [_operation_out(o, existing) for o in found.operations]
    else:
        items = [_method_out(m, existing) for m in found.methods]
    return DiscoveredOut(kind=ServiceKind(found.kind), tools=items, services=found.services)


def _operation_out(o: rest_up.Operation, existing: set[str]) -> DiscoveredToolOut:
    return DiscoveredToolOut(
        key=o.key,
        name=o.name,
        label=o.key,
        description=o.description,
        effect=o.effect,
        input_schema=schema_from_params(o.params),
        unsupported=o.unsupported,
        exists=o.name in existing,
    )


def _method_out(m: grpc_up.Method, existing: set[str]) -> DiscoveredToolOut:
    return DiscoveredToolOut(
        key=m.key,
        name=m.name,
        label=m.key,
        description=f"gRPC {m.key}",
        effect=m.effect,
        input_schema=m.input_schema,
        stream=m.stream,
        unsupported=m.unsupported,
        exists=m.name in existing,
    )


def key_ref(k: ApiKey) -> KeyRefOut:
    return KeyRefOut(
        id=k.uuid,
        key_type=k.key_type,
        name=k.name,
        status=KeyStatus(k.status),
        holder_uid=k.holder,
        client_code=k.client_code,
    )


def key_grant_out(key: ApiKey, held: KeyScope) -> KeyGrantOut:
    return KeyGrantOut(key=key_ref(key), scope=held.scope, tools=list(held.tools))


def scopes_of(access: KeyAccess | None, services: dict[str, AnyService]) -> list[ServiceScopeOut]:
    if access is None:
        return []
    out: list[ServiceScopeOut] = []
    for name, svc in sorted(services.items()):
        if svc.visibility != "private":
            continue
        if name in access.servers:
            out.append(
                ServiceScopeOut(service=name, display_name=svc.display_name, scope=GrantScope.ALL)
            )
        elif tools := sorted(access.tools_of(name)):
            out.append(
                ServiceScopeOut(
                    service=name, display_name=svc.display_name, scope=GrantScope.TOOLS, tools=tools
                )
            )
    return out


def key_out(
    k: ApiKey, grants: list[ServiceScopeOut] | None = None, *, holder_active: bool | None = None
) -> KeyOut:
    return KeyOut(
        id=k.uuid,
        key_type=k.key_type,
        user_uid=k.user_uuid,
        client_type=k.client_type,
        client_code=k.client_code,
        name=k.name,
        holder_uid=k.holder,
        holder_active=holder_active,
        masked=KeySecret.mask(k.secret_tail),
        status=KeyStatus(k.status),
        created_by=k.created_by,
        created_at=k.created_at,
        rotated_at=k.rotated_at,
        grants=grants or [],
    )


def metadata_out(svc: AnyService, tools: list[AnyTool]) -> MetadataServiceOut:
    current = [tool for tool in tools if tool.removed_at is None]
    out_tools = []
    for tool in current:
        issues = list(tool.issues) + ([DISABLED_ISSUE] if tool.status == "disabled" else [])
        out_tools.append(
            MetadataToolOut(
                name=tool.name,
                model_name=model_name(svc.name, tool.name),
                description=tool.description,
                input_schema=tool.input_schema,
                annotations=tool.annotations,
                read_only=read_only(tool.annotations),
                effect=tool.effect,
                digest=tool.digest,
                issues=issues,
                status="invalid" if issues else "ok",
                changed_at=tool.changed_at,
                previous=tool.previous,
            )
        )
    return MetadataServiceOut(
        name=svc.name,
        display_name=svc.display_name,
        description=svc.description,
        kind=ServiceKind(svc.kind),
        visibility=svc.visibility,
        enabled=svc.status == "enabled",
        platform=svc.platform,
        fetched_at=svc.fetched_at,
        fetch_error=svc.fetch_problem,
        changed_at=svc.changed_at,
        content_hash=svc.content_hash or content_hash(tool.digest for tool in current),
        tools=out_tools,
        removed_tools=sorted(tool.name for t in tools if tool.removed_at is not None),
    )
