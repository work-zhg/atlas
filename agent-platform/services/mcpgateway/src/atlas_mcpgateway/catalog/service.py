from __future__ import annotations

import builtins
import logging
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from atlas_base import said, utcnow
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import AuditLog
from ..db.models import AnyService, AnyTool, McpPlatformService, McpService
from ..errors import Conflict, Forbidden, Invalid
from ..i18n import t
from ..params import DISCOVERY_TIMEOUT_S, gateway_config
from ..settings import GatewaySettings
from ..upstream import DiscoveryFailed, UpstreamUnavailable
from ..upstream import grpc as grpc_up
from ..upstream import rest as rest_up
from ..upstream.credentials import UpstreamCredential
from ..upstream.gateway import UpstreamGateway
from ..upstream.kinds import Effect, ServiceKind
from ..upstream.mcp import TRANSPORTS
from ..upstream.spec import Discovered, UpstreamSpec
from .definitions import (
    SERVICE_NAME_PATTERN,
    ToolDefinition,
    annotations_for,
    content_hash,
    define,
    normalize,
    schema_from_params,
)
from .events import CatalogEvents
from .repository import ServiceRepository
from .sync import DefinitionSync, tool_from

__all__ = ["NewTool", "Preview", "ServiceCatalog", "validate_connection"]

logger = logging.getLogger(__name__)

_SERVICE_NAME = re.compile(SERVICE_NAME_PATTERN)
_ADDRESS = re.compile(r"^[\w.-]+:\d{1,5}$")
_DISCOVERY = ("reflection", "descriptor")


def _http_url(value: Any, label: str, *, required: bool = True) -> str:
    url = str(value or "").strip()
    if not url and not required:
        return ""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Invalid(t("service.badUrl", label=label))
    return url


def validate_connection(kind: str, raw: Mapping[str, Any]) -> dict[str, Any]:
    kind = ServiceKind.parse(kind)
    if kind == ServiceKind.MCP:
        transport = str(raw.get("transport") or "streamable")
        if transport not in TRANSPORTS:
            raise Invalid(t("service.badTransport"))
        return {"url": _http_url(raw.get("url"), t("service.mcpUrl")), "transport": transport}
    if kind == ServiceKind.REST:
        return {
            "base_url": _http_url(raw.get("base_url"), "Base URL"),
            "spec_url": _http_url(raw.get("spec_url"), t("service.openApiUrl"), required=False),
        }
    if kind == ServiceKind.GRPC:
        address = str(raw.get("address") or "").strip()
        if not _ADDRESS.match(address):
            raise Invalid(t("service.grpcAddress"))
        tls = str(raw.get("tls") or "plaintext")
        if tls not in grpc_up.TLS_MODES:
            raise Invalid(t("service.badSecurity"))
        discovery = str(raw.get("discovery") or "reflection")
        if discovery not in _DISCOVERY:
            raise Invalid(t("service.badDiscovery"))
        return {"address": address, "tls": tls, "discovery": discovery, "services": []}
    raise AssertionError(kind)


def _defined(
    service: str, name: str, description: str, schema: Mapping[str, Any], effect: Effect
) -> ToolDefinition:
    return define(service, name, description, schema, annotations_for(effect))


@dataclass(frozen=True)
class NewTool:
    name: str
    description: str
    effect: Effect
    mapping: Mapping[str, Any]


@dataclass
class Preview:
    found: Discovered
    definitions: list[ToolDefinition] = field(default_factory=list)


class ServiceCatalog:
    def __init__(
        self,
        session: AsyncSession,
        settings: GatewaySettings,
        upstream: UpstreamGateway,
        events: CatalogEvents,
        *,
        platform: bool = False,
    ) -> None:
        self.session = session
        self.settings = settings
        self.upstream = upstream
        self.events = events
        self.platform = platform
        self.repo = ServiceRepository(session, platform=platform)
        self.sync = DefinitionSync(self.repo, upstream)

    async def list(self) -> list[AnyService]:
        return await self.repo.list()

    async def platform_services(self) -> builtins.list[McpPlatformService]:
        return await self.repo.platform_services()

    async def find(self, name: str) -> AnyService | None:
        return await self.repo.find(name)

    async def get(self, name: str) -> AnyService:
        return await self.repo.get(name)

    async def named(self, names: Collection[str]) -> dict[str, AnyService]:
        return await self.repo.named(names)

    async def get_many(self, names: Collection[str]) -> dict[str, AnyService]:
        return await self.repo.get_many(names)

    async def tools(
        self, svc: AnyService, *, include_removed: bool = False
    ) -> builtins.list[AnyTool]:
        return await self.repo.tools(svc, include_removed=include_removed)

    async def tools_of(
        self, services: Collection[AnyService], *, include_removed: bool = False
    ) -> dict[UUID, builtins.list[AnyTool]]:
        return await self.repo.tools_of(services, include_removed=include_removed)

    async def discover(
        self,
        *,
        kind: str,
        connection: Mapping[str, Any],
        credential: Mapping[str, Any],
        secret: str | None,
        descriptor: bytes | None,
        service: str = "preview",
        previous: AnyService | None = None,
    ) -> Preview:
        conn = validate_connection(kind, connection)
        sealed = None
        if previous is not None and not secret:
            sealed = previous.credential_secret_kms
            secret = None if sealed else previous.credential_secret
        cred = UpstreamCredential.validate(
            kind, credential, secret or sealed, previous=previous.credential if previous else None
        )
        if kind == ServiceKind.GRPC and conn["discovery"] == "descriptor" and descriptor is None:
            if previous is not None and previous.descriptor is not None:
                descriptor = previous.descriptor
            else:
                raise Invalid(t("grpc.descriptorRequired"))
        spec = UpstreamSpec(
            kind,
            conn,
            UpstreamCredential.of(cred, secret, sealed=sealed),
            descriptor,
            platform=self.platform,
        )
        await self._check_addresses(spec)
        timeout = await gateway_config().get(DISCOVERY_TIMEOUT_S)
        try:
            found = await self.upstream.discover(spec, timeout_s=timeout)
        except DiscoveryFailed as exc:
            raise Invalid(said(exc), code="DISCOVERY_FAILED") from exc
        return Preview(found, [normalize(service, t) for t in found.tools])

    async def _check_addresses(self, spec: UpstreamSpec) -> None:
        try:
            await self.upstream.check_addresses(spec)
        except UpstreamUnavailable as exc:
            raise Invalid(said(exc), code="UPSTREAM_ADDRESS") from exc

    async def register(
        self,
        *,
        kind: str,
        name: str,
        display_name: str,
        description: str,
        visibility: str,
        connection: Mapping[str, Any],
        credential: Mapping[str, Any],
        secret: str | None,
        pass_identity: bool,
        selected: Sequence[str],
        descriptor: bytes | None,
        actor: str,
    ) -> AnyService:
        if not _SERVICE_NAME.match(name):
            raise Invalid(t("service.badName"))
        existing = await self.repo.find(name)
        if existing is not None and existing.platform and not self.platform:
            raise Conflict(t("service.nameReserved", name=name), code="SERVICE_EXISTS")
        if existing is not None or (self.platform and await self._taken_by_a_tenant(name)):
            raise Conflict(
                t("service.exists", name=name),
                code="SERVICE_EXISTS",
            )
        if self.platform:
            if kind == ServiceKind.MCP:
                raise Invalid(t("service.platformKinds"))
            visibility = "public"
        if visibility not in ("public", "private"):
            raise Invalid(t("service.badVisibility"))
        conn = validate_connection(kind, connection)
        cred = UpstreamCredential.validate(kind, credential, secret, previous=None)
        preview = await self.discover(
            kind=kind,
            connection=conn,
            credential=cred,
            secret=secret,
            descriptor=descriptor,
            service=name,
        )
        tools = self._pick(name, preview, selected)
        if kind == ServiceKind.GRPC:
            conn["services"] = preview.found.services
        row = self.repo.service_model(
            name=name,
            display_name=display_name or name,
            description=description,
            kind=kind,
            visibility=visibility,
            connection=conn,
            credential=cred,
            credential_secret_kms=await self.upstream.seal(secret) if secret else None,
            credential_tail=secret[-4:] if secret else "",
            descriptor=preview.found.descriptor,
            pass_identity=pass_identity,
            status="enabled",
            created_by=actor,
            updated_by=actor,
        )
        self.session.add(row)
        await self.session.flush()
        for tool in tools:
            tool.service_uuid = row.uuid
            self.session.add(tool)
        if kind == ServiceKind.MCP:
            row.fetched_at = utcnow()
            row.content_hash = content_hash(t.digest for t in tools)
        await self.session.flush()
        if not self.platform:
            await self.events.service_registered(row, actor)
        self._audit(
            actor=actor,
            action="service.create",
            target=name,
            kind=kind,
            visibility=visibility,
            tools=[t.name for t in tools],
        )
        return row

    async def _taken_by_a_tenant(self, name: str) -> bool:
        with TenantScope.system(SystemReason.OPS):
            hit = await self.session.scalar(
                select(McpService.id).where(McpService.name == name).limit(1)
            )
        return hit is not None

    async def _editable(self, name: str) -> AnyService:
        row = await self.repo.get(name)
        if row.platform and not self.platform:
            raise Forbidden(t("service.platformOnly", name=name))
        return row

    def _audit(self, *, actor: str, action: str, target: str, **detail: Any) -> None:
        if self.platform:
            logger.info("平台服务 %s：%s（%s）%s", target, action, actor, detail)
            return
        AuditLog.record(self.session, actor=actor, action=action, target=target, **detail)

    def _pick(
        self, service: str, preview: Preview, selected: Sequence[str]
    ) -> builtins.list[AnyTool]:
        found = preview.found
        if found.kind == ServiceKind.MCP:
            return [tool_from(d, self.repo.tool_model) for d in preview.definitions]
        wanted = list(dict.fromkeys(selected))
        if found.kind == ServiceKind.REST:
            by_key = {o.key: o for o in found.operations}
            ops = [by_key.get(k) for k in wanted]
            missing = [k for k, o in zip(wanted, ops, strict=True) if o is None]
            if missing:
                raise Invalid(t("rest.operationsMissing", missing=list(missing)))
            bad = [o.key for o in ops if o is not None and o.unsupported]
            if bad:
                raise Invalid(t("rest.operationsUnsupported", bad=list(bad)))
            if found.operations and not wanted:
                raise Invalid(t("rest.selectOperation"))
            return [
                self._rest_tool(service, o.name, o.description, o.effect, o.mapping())
                for o in ops
                if o is not None
            ]
        method_of = {m.key: m for m in found.methods}
        methods = [method_of.get(k) for k in wanted]
        missing = [k for k, m in zip(wanted, methods, strict=True) if m is None]
        if missing:
            raise Invalid(t("grpc.methodsMissing", missing=list(missing)))
        bad = [m.key for m in methods if m is not None and m.unsupported]
        if bad:
            raise Invalid(t("grpc.methodsUnsupported", bad=list(bad)))
        if not wanted:
            raise Invalid(t("grpc.selectMethod"))
        return [self._grpc_tool(service, m) for m in methods if m is not None]

    def _rest_tool(
        self, service: str, name: str, description: str, effect: Effect, mapping: Mapping[str, Any]
    ) -> AnyTool:
        clean = rest_up.validate(mapping)
        d = _defined(service, name, description, schema_from_params(clean["params"]), effect)
        tool = tool_from(d, self.repo.tool_model)
        tool.mapping, tool.effect = clean, effect
        return tool

    def _grpc_tool(self, service: str, m: grpc_up.Method) -> AnyTool:
        d = _defined(service, m.name, f"gRPC {m.key}", m.input_schema, m.effect)
        tool = tool_from(d, self.repo.tool_model)
        tool.mapping, tool.effect = m.mapping(), m.effect
        return tool

    async def update(self, name: str, changes: Mapping[str, Any], *, actor: str) -> AnyService:
        row = await self._editable(name)
        if "visibility" in changes and changes["visibility"] not in ("public", "private"):
            raise Invalid(t("service.badVisibility"))
        renamed = bool(changes.get("display_name")) and changes["display_name"] != row.display_name
        for key in ("display_name", "description", "visibility"):
            if key in changes and changes[key] is not None:
                setattr(row, key, changes[key])
        row.updated_by = actor
        if renamed:
            await self.events.service_renamed(row)
        self._audit(actor=actor, action="service.update", target=name, changes=dict(changes))
        return row

    async def change_connection(
        self, name: str, connection: Mapping[str, Any], *, pass_identity: bool, actor: str
    ) -> AnyService:
        row = await self._editable(name)
        conn = validate_connection(row.kind, connection)
        await self._check_addresses(
            UpstreamSpec(
                row.kind, conn, UpstreamCredential.of(row.credential, None), platform=self.platform
            )
        )
        if row.kind == ServiceKind.GRPC:
            conn["services"] = row.connection.get("services") or []
        row.connection, row.pass_identity, row.updated_by = conn, pass_identity, actor
        self._audit(actor=actor, action="service.connection", target=name, connection=conn)
        if row.kind == ServiceKind.MCP:
            await self.refresh(row)
        return row

    async def change_credential(
        self, name: str, credential: Mapping[str, Any], secret: str | None, *, actor: str
    ) -> AnyService:
        row = await self._editable(name)
        cred = UpstreamCredential.validate(row.kind, credential, secret, previous=row.credential)
        await self._check_addresses(
            UpstreamSpec(
                row.kind, row.connection, UpstreamCredential.of(cred, None), platform=self.platform
            )
        )
        if secret:
            row.credential_secret_kms = await self.upstream.seal(secret)
            row.credential_tail, row.credential_secret = secret[-4:], None
        elif cred["type"] == "none":
            row.credential_secret_kms = row.credential_secret = None
            row.credential_tail = ""
        row.credential, row.updated_by = cred, actor
        self._audit(actor=actor, action="service.credential", target=name, type=cred["type"])
        return row

    async def set_enabled(self, name: str, enabled: bool, *, actor: str) -> AnyService:
        row = await self._editable(name)
        row.status = "enabled" if enabled else "disabled"
        row.updated_by = actor
        self._audit(
            actor=actor,
            action="service.enable" if enabled else "service.disable",
            target=name,
        )
        return row

    async def claim_due(self) -> builtins.list[tuple[str, UUID]]:
        return await self.sync.claim_due()

    async def refresh(self, row: AnyService, *, manual: bool = False) -> AnyService:
        removed = await self.sync.refresh(row, manual=manual)
        if removed:
            await self.events.tools_removed(row, removed)
        return row

    async def reimport(
        self,
        name: str,
        selected: Sequence[str],
        *,
        descriptor: bytes | None,
        actor: str,
    ) -> builtins.list[str]:
        row = await self._editable(name)
        if row.kind == ServiceKind.MCP:
            raise Invalid(t("service.useRefresh"))
        preview = await self.preview_of(row, descriptor=descriptor)
        existing = {t.name for t in await self.repo.tools(row, include_removed=True)}
        tools = [t for t in self._pick(row.name, preview, selected) if t.name not in existing]
        for tool in tools:
            tool.service_uuid = row.uuid
            self.session.add(tool)
        if row.kind == ServiceKind.GRPC:
            row.descriptor = preview.found.descriptor
            row.connection = {**row.connection, "services": preview.found.services}
        await self.session.flush()
        self._audit(
            actor=actor,
            action="service.import",
            target=name,
            tools=[t.name for t in tools],
        )
        return [t.name for t in tools]

    async def preview_of(self, row: AnyService, *, descriptor: bytes | None = None) -> Preview:
        return await self.discover(
            kind=row.kind,
            connection=row.connection,
            credential=row.credential,
            secret=None,
            descriptor=descriptor,
            service=row.name,
            previous=row,
        )

    async def add_tools(
        self, name: str, tools: Sequence[NewTool], *, actor: str
    ) -> Sequence[AnyTool]:
        row = await self._editable(name)
        if row.kind != ServiceKind.REST:
            raise Invalid(t("tool.restOnly"))
        taken = {t.name for t in await self.repo.tools(row, include_removed=True)}
        rows = []
        for new in tools:
            rest_up.check_name(new.name)
            if not new.description.strip():
                raise Invalid(t("tool.descriptionRequired"))
            if new.effect not in ("read", "write", "destructive"):
                raise Invalid(t("tool.badEffect"))
            if new.name in taken:
                raise Conflict(t("tool.nameTaken", name=new.name))
            taken.add(new.name)
            tool = self._rest_tool(
                row.name, new.name, new.description.strip(), new.effect, new.mapping
            )
            tool.service_uuid = row.uuid
            rows.append(tool)
        self.session.add_all(rows)
        await self.session.flush()
        for tool in rows:
            self._audit(actor=actor, action="tool.create", target=f"{name}/{tool.name}")
        return rows

    async def edit_tool(
        self,
        name: str,
        tool_name: str,
        *,
        description: str | None,
        effect: Effect | None,
        mapping: Mapping[str, Any] | None,
        actor: str,
    ) -> AnyTool:
        row = await self._editable(name)
        if row.kind == ServiceKind.MCP:
            raise Invalid(t("tool.proxyReadOnly"))
        tool = await self.repo.tool(row, tool_name)
        if effect is not None and effect not in ("read", "write", "destructive"):
            raise Invalid(t("tool.badEffect"))
        if description is not None and not description.strip():
            raise Invalid(t("tool.descriptionEmpty"))
        new_desc = description.strip() if description is not None else tool.description
        new_effect = effect or tool.effect
        new_mapping: Mapping[str, Any] | None
        if row.kind == ServiceKind.REST:
            new_mapping = rest_up.validate(
                {**(tool.mapping or {}), **mapping} if mapping is not None else tool.mapping or {}
            )
            schema = schema_from_params(new_mapping["params"])
        else:
            new_mapping, schema = tool.mapping, tool.input_schema
        d = _defined(row.name, tool.name, new_desc, schema, new_effect)
        if d.digest != tool.digest:
            tool.previous = {
                "description": tool.description,
                "input_schema": tool.input_schema,
                "annotations": tool.annotations,
                "digest": tool.digest,
            }
            tool.changed_at = utcnow()
        tool.description, tool.input_schema, tool.annotations = d.description, schema, d.annotations
        tool.digest, tool.issues, tool.effect, tool.mapping = (
            d.digest,
            list(d.issues),
            new_effect,
            new_mapping,
        )
        self._audit(actor=actor, action="tool.update", target=f"{name}/{tool_name}")
        return tool

    async def delete_tool(self, name: str, tool_name: str, *, actor: str) -> None:
        row = await self._editable(name)
        if row.kind == ServiceKind.MCP:
            raise Invalid(t("tool.proxyNoDelete"))
        tool = await self.repo.tool(row, tool_name)
        await self.session.delete(tool)
        await self.session.flush()
        await self.events.tools_removed(row, [tool_name])
        self._audit(actor=actor, action="tool.delete", target=f"{name}/{tool_name}")

    async def set_tool_status(
        self, name: str, tool_name: str, *, active: bool, actor: str
    ) -> AnyTool:
        row = await self._editable(name)
        tool = await self.repo.tool(row, tool_name)
        tool.status = "active" if active else "disabled"
        self._audit(
            actor=actor,
            action="tool.enable" if active else "tool.disable",
            target=f"{name}/{tool_name}",
        )
        return tool
