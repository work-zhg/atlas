from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Sequence

from ..access.authorization import Access
from ..access.key_access import KeyAccess
from ..access.service_scope import MemberKind, ServiceScope
from ..catalog.definitions import content_hash, model_name, schema_from_params
from ..catalog.failures import failing_text
from ..db.models import AnyService, AnyTool, ApiKey, KeyStatus
from ..i18n import t
from ..keys.secret import KeySecret
from ..upstream import grpc as grpc_up
from ..upstream import rest as rest_up
from ..upstream.credentials import hint
from ..upstream.kinds import ServiceKind
from ..upstream.problems import ConnectProblem
from ..upstream.spec import Discovered
from .schemas import (
    CredentialOut,
    DiscoveredOut,
    DiscoveredToolOut,
    FailingOut,
    KeyOut,
    ManageOut,
    MemberOut,
    MetadataServiceOut,
    MetadataToolOut,
    MyAccessOut,
    NewsOut,
    OwnerOut,
    ScopeOut,
    ServiceDetailOut,
    ServiceOut,
    ToolOut,
)

DISABLED_ISSUE = t("tool.disabledByAdmin")


def credential_out(svc: AnyService) -> CredentialOut:
    return CredentialOut.model_validate(
        {"type": "none", **(svc.credential or {}), "hint": hint(svc.credential_tail)}
    )


def my_access(svc: AnyService, *, owner: bool, access: KeyAccess | None) -> MyAccessOut:
    if svc.visibility == "public":
        return MyAccessOut(owner=owner, scope="public")
    if access is None or not access.touches(svc.name):
        return MyAccessOut(owner=owner)
    if svc.name in access.servers:
        return MyAccessOut(owner=owner, scope="all")
    return MyAccessOut(owner=owner, scope="tools", tools=sorted(access.tools_of(svc.name)))


def owners_out(access: Access | None) -> list[OwnerOut]:
    owners = access.owners if access is not None else []
    return [OwnerOut(user_id=e.subject_id, name=e.subject_name) for e in owners]


def scope_out(scope: ServiceScope, access: Access | None, *, can_edit: bool) -> ScopeOut:
    return ScopeOut(
        everyone=scope.everyone,
        members=[
            MemberOut(
                kind=m.kind,
                id=m.id,
                name=m.name,
                tools=None if m.tools is None else list(m.tools),
            )
            for m in scope.members
        ],
        owners=owners_out(access),
        can_edit=can_edit,
    )


def _failing(svc: AnyService) -> FailingOut | None:
    if svc.failing_since is None:
        return None
    problem = ConnectProblem(svc.failure_kind or ConnectProblem.UNREACHABLE)
    return FailingOut(problem=problem, text=failing_text(problem), since=svc.failing_since)


def _news(tools: Sequence[AnyTool]) -> NewsOut:
    added = [tool for tool in tools if tool.news == "added"]
    counted = Counter(tool.news for tool in tools)
    return NewsOut(
        added=len(added),
        added_off=sum(tool.status != "active" for tool in added),
        changed=counted["changed"],
        stopped=counted["stopped"],
        removed=counted["removed"],
    )


def service_out(
    svc: AnyService,
    tools: Sequence[AnyTool],
    *,
    scope: ServiceScope,
    access: Access | None,
    my: MyAccessOut,
    manages: bool,
) -> ServiceOut:
    current = [tool for tool in tools if tool.removed_at is None]
    manage = ManageOut(
        connection={k: v for k, v in svc.connection.items() if k != "skipped"},
        credential=credential_out(svc),
        pass_identity=svc.pass_identity,
        people=len(scope.of(MemberKind.PERSON)),
        news=_news(tools),
    )
    return ServiceOut(
        name=svc.name,
        display_name=svc.display_name,
        description=svc.description,
        kind=ServiceKind(svc.kind),
        status=svc.status,
        platform=svc.platform,
        everyone=scope.everyone,
        agents=[m.id for m in scope.of(MemberKind.AGENT)],
        owners=owners_out(access),
        failing=_failing(svc),
        fetched_at=svc.fetched_at,
        tool_count=len(current),
        active_tool_count=sum(tool.callable() for tool in current),
        my=my,
        manage=manage if manages and not svc.platform else None,
        created_at=svc.created_at,
        updated_at=svc.updated_at,
    )


def tool_out(tool: AnyTool, *, manages: bool = True) -> ToolOut:
    return ToolOut(
        name=tool.name,
        scene=tool.scene,
        description=tool.description,
        input_schema=tool.input_schema,
        effect=tool.effect,
        status=tool.status,
        callable=tool.callable(),
        issues=list(tool.issues),
        news=tool.news if manages else None,
        changed_at=tool.changed_at,
        mapping=tool.mapping if manages else None,
    )


def service_detail(
    out: ServiceOut, svc: AnyService, tools: Sequence[AnyTool], *, can_manage: bool
) -> ServiceDetailOut:
    manages = out.manage is not None
    current = [tool for tool in tools if tool.removed_at is None]
    return ServiceDetailOut(
        **out.model_dump(),
        tools=[tool_out(x, manages=manages) for x in current if manages or x.callable()],
        removed_tools=[tool.name for tool in tools if manages and tool.news == "removed"],
        skipped=list(svc.connection.get("skipped") or ()) if manages else [],
        can_manage=can_manage and not svc.platform,
        can_assign=out.my.owner and not svc.platform,
    )


def discovered_out(found: Discovered, existing: Collection[str]) -> DiscoveredOut:
    if found.kind == ServiceKind.REST:
        items = [_operation_out(o, existing) for o in found.operations]
    else:
        items = [_method_out(m, existing) for m in found.methods]
    return DiscoveredOut(kind=ServiceKind(found.kind), tools=items, services=found.services)


def _operation_out(o: rest_up.Operation, existing: Collection[str]) -> DiscoveredToolOut:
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


def _method_out(m: grpc_up.Method, existing: Collection[str]) -> DiscoveredToolOut:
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


def key_out(key: ApiKey, *, holder_active: bool | None = None) -> KeyOut:
    assert key.user_uuid is not None
    return KeyOut(
        id=key.uuid,
        user_uid=key.user_uuid,
        name=key.name,
        masked=KeySecret.mask(key.secret_tail),
        status=KeyStatus(key.status),
        holder_active=holder_active,
        created_at=key.created_at,
        rotated_at=key.rotated_at,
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
                description=tool.told(),
                input_schema=tool.input_schema,
                annotations=tool.told_annotations(),
                read_only=tool.effect == "read",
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
        removed_tools=sorted(tool.name for tool in tools if tool.removed_at is not None),
    )
