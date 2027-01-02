from __future__ import annotations

import builtins
import logging
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_tenancy import SystemReason, TenantScope
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import AuditLog
from ..db.models import AnyService, AnyTool, McpPlatformService, McpService, ServiceStatus
from ..errors import Conflict, ConnectFailed, Forbidden, Invalid
from ..i18n import t
from ..params import DISCOVERY_TIMEOUT_S, gateway_config
from ..upstream import DiscoveryFailed, UpstreamUnavailable
from ..upstream import rest as rest_up
from ..upstream.credentials import UpstreamCredential
from ..upstream.gateway import UpstreamGateway
from ..upstream.kinds import Effect, ServiceKind
from ..upstream.spec import Discovered, UpstreamSpec
from .connection import validate_connection
from .definitions import (
    SERVICE_NAME_PATTERN,
    annotations_for,
    check,
    content_hash,
    define,
    schema_from_params,
)
from .effects import EffectPolicy
from .events import CatalogEvents
from .failures import connect_failed
from .health import ServiceHealth
from .repository import ServiceRepository
from .sync import DefinitionSync
from .tools import NewTool, ToolMaker

__all__ = ["NewService", "NewTool", "ServiceCatalog", "ToolChange"]

logger = logging.getLogger(__name__)

_SERVICE_NAME = re.compile(SERVICE_NAME_PATTERN)


@dataclass(frozen=True)
class NewService:
    name: str
    display_name: str
    description: str
    spec: UpstreamSpec
    found: Discovered
    visibility: str = "private"
    pass_identity: bool = False
    status: ServiceStatus = "enabled"


@dataclass(frozen=True)
class ToolChange:
    description: str | None = None
    effect: Effect | None = None
    mapping: Mapping[str, Any] | None = None


class ServiceCatalog:
    def __init__(
        self,
        session: AsyncSession,
        upstream: UpstreamGateway,
        events: CatalogEvents,
        *,
        platform: bool = False,
    ) -> None:
        self.session = session
        self.upstream = upstream
        self.events = events
        self.platform = platform
        self.repo = ServiceRepository(session, platform=platform)
        self.sync = DefinitionSync(self.repo, upstream)

    async def list(self, *, drafts: bool = False) -> list[AnyService]:
        return await self.repo.list(drafts=drafts)

    async def platform_services(self) -> builtins.list[McpPlatformService]:
        return await self.repo.platform_services()

    async def find(self, name: str) -> AnyService | None:
        return await self.repo.find(name, drafts=True)

    async def get(self, name: str) -> AnyService:
        return await self.repo.get(name, drafts=True)

    async def named(self, names: Collection[str]) -> dict[str, AnyService]:
        return await self.repo.named(names)

    async def tools(
        self, svc: AnyService, *, include_removed: bool = False
    ) -> builtins.list[AnyTool]:
        return await self.repo.tools(svc, include_removed=include_removed)

    async def tools_of(
        self, services: Collection[AnyService], *, include_removed: bool = False
    ) -> dict[UUID, builtins.list[AnyTool]]:
        return await self.repo.tools_of(services, include_removed=include_removed)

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
        actor: str,
    ) -> AnyService:
        await self.require_free(name)
        if self.platform:
            if kind == ServiceKind.MCP:
                raise Invalid(t("service.platformKinds"))
            visibility = "public"
        if visibility not in ("public", "private"):
            raise Invalid(t("service.badVisibility"))
        spec = UpstreamSpec(
            kind,
            validate_connection(kind, connection),
            UpstreamCredential.of(
                UpstreamCredential.validate(kind, credential, secret, previous=None), secret
            ),
            platform=self.platform,
        )
        found = await self._discover(spec)
        tools = ToolMaker(name, self.repo.tool_model).chosen(found, selected)
        for tool in tools:
            tool.status = "active"
        new = NewService(
            name=name,
            display_name=display_name or name,
            description=description,
            spec=spec,
            found=found,
            visibility=visibility,
            pass_identity=pass_identity,
        )
        row = await self.add(new, tools, actor=actor)
        if not self.platform:
            await self.events.service_registered(row, [actor])
        return row

    async def add(self, new: NewService, tools: Sequence[AnyTool], *, actor: str) -> AnyService:
        spec, secret = new.spec, new.spec.credential.secret
        connection = dict(spec.connection)
        if spec.kind == ServiceKind.GRPC:
            connection["services"] = new.found.services
        row = self.repo.service_model(
            name=new.name,
            display_name=new.display_name,
            description=new.description,
            kind=spec.kind,
            visibility=new.visibility,
            connection=connection,
            credential=dict(spec.credential.fields),
            credential_secret_kms=await self.upstream.seal(secret) if secret else None,
            credential_tail=secret[-4:] if secret else "",
            descriptor=new.found.descriptor,
            pass_identity=new.pass_identity,
            status=new.status,
            created_by=actor,
            updated_by=actor,
        )
        if spec.kind == ServiceKind.MCP:
            row.fetched_at = utcnow()
            row.content_hash = content_hash(tool.digest for tool in tools)
        self.session.add(row)
        await self.session.flush()
        for tool in tools:
            tool.service_uuid = row.uuid
        self.session.add_all(tools)
        await self.session.flush()
        self.audit(
            actor=actor,
            action="service.create",
            target=new.name,
            kind=spec.kind,
            status=new.status,
            tools=[tool.name for tool in tools],
        )
        return row

    async def require_free(self, name: str) -> None:
        if not _SERVICE_NAME.match(name):
            raise Invalid(t("service.badName"))
        existing = await self.repo.find(name, drafts=True)
        if existing is not None and existing.platform and not self.platform:
            raise Conflict(t("service.nameReserved", name=name), code="SERVICE_EXISTS")
        if existing is not None or (self.platform and await self._taken_by_a_tenant(name)):
            raise Conflict(t("service.exists", name=name), code="SERVICE_EXISTS")

    async def _taken_by_a_tenant(self, name: str) -> bool:
        with TenantScope.system(SystemReason.OPS):
            hit = await self.session.scalar(
                select(McpService.id).where(McpService.name == name).limit(1)
            )
        return hit is not None

    async def editable(self, name: str) -> AnyService:
        row = await self.get(name)
        if row.platform and not self.platform:
            raise Forbidden(t("service.platformOnly", name=name))
        return row

    async def live(self, name: str) -> AnyService:
        row = await self.editable(name)
        if row.drafting:
            raise Conflict(t("service.stillDraft"))
        return row

    def audit(self, *, actor: str, action: str, target: str, **detail: Any) -> None:
        if self.platform:
            logger.info("平台服务 %s：%s（%s）%s", target, action, actor, detail)
            return
        AuditLog.record(self.session, actor=actor, action=action, target=target, **detail)

    async def update(self, name: str, changes: Mapping[str, Any], *, actor: str) -> AnyService:
        row = await self.editable(name)
        given = {k: v for k, v in changes.items() if v is not None}
        new_name = given.pop("name", name)
        if new_name != name:
            await self._rename(row, new_name)
        titled = given.get("display_name", row.display_name) != row.display_name
        for key, value in given.items():
            setattr(row, key, value)
        row.updated_by = actor
        if titled and not row.drafting:
            await self.events.service_renamed(row)
        before = {"previous_name": name} if new_name != name else {}
        self.audit(
            actor=actor, action="service.update", target=row.name, changes=dict(given), **before
        )
        return row

    async def _rename(self, row: AnyService, name: str) -> None:
        if not row.drafting:
            raise Conflict(t("service.nameFixed"))
        await self.require_free(name)
        try:
            async with self.session.begin_nested():
                row.name = name
        except IntegrityError as exc:
            raise Conflict(t("service.exists", name=name), code="SERVICE_EXISTS") from exc
        for tool in await self.repo.tools(row, include_removed=True):
            tool.issues = check(name, tool.name, tool.input_schema)

    async def set_enabled(self, name: str, enabled: bool, *, actor: str) -> AnyService:
        row = await self.live(name)
        row.status = "enabled" if enabled else "disabled"
        row.updated_by = actor
        action = "service.enable" if enabled else "service.disable"
        self.audit(actor=actor, action=action, target=name)
        return row

    async def claim_due(self) -> builtins.list[tuple[str, UUID]]:
        return await self.sync.claim_due()

    async def refresh(self, row: AnyService, *, manual: bool = False) -> AnyService:
        await self.sync.refresh(row, manual=manual)
        return row

    async def check(self, name: str) -> ConnectFailed | None:
        row = await self.editable(name)
        try:
            await self._reach(row)
        except DiscoveryFailed as exc:
            ServiceHealth.failed(row, exc.problem)
            return connect_failed(exc, row.upstream_spec().targets()[0])
        ServiceHealth.recovered(row)
        return None

    async def _reach(self, row: AnyService) -> None:
        if row.kind == ServiceKind.REST and not row.connection.get("spec_url"):
            try:
                await self.upstream.probe(row.connection["base_url"], platform=row.platform)
            except UpstreamUnavailable as exc:
                raise DiscoveryFailed.of(exc) from exc
            return
        timeout = await gateway_config().get(DISCOVERY_TIMEOUT_S)
        await self.upstream.discover(row.upstream_spec(again=True), timeout_s=timeout)

    async def _discover(self, spec: UpstreamSpec) -> Discovered:
        timeout = await gateway_config().get(DISCOVERY_TIMEOUT_S)
        try:
            return await self.upstream.discover(spec, timeout_s=timeout)
        except DiscoveryFailed as exc:
            raise connect_failed(exc, spec.targets()[0]) from exc

    async def rediscover(self, row: AnyService, *, file: bytes | None = None) -> Discovered:
        if row.kind == ServiceKind.MCP:
            raise Invalid(t("service.useRefresh"))
        return await self._discover(row.upstream_spec(file=file, again=True))

    async def reimport(
        self, name: str, selected: Sequence[str], *, file: bytes | None, actor: str
    ) -> builtins.list[str]:
        row = await self.editable(name)
        found = await self.rediscover(row, file=file)
        existing = {tool.name for tool in await self.repo.tools(row, include_removed=True)}
        maker = ToolMaker(row.name, self.repo.tool_model)
        tools = [tool for tool in maker.chosen(found, selected) if tool.name not in existing]
        for tool in tools:
            tool.service_uuid = row.uuid
        self.session.add_all(tools)
        if row.kind == ServiceKind.GRPC:
            row.descriptor = found.descriptor
            row.connection = {**row.connection, "services": found.services}
        await self.session.flush()
        added = [tool.name for tool in tools]
        self.audit(actor=actor, action="service.import", target=name, tools=added)
        return added

    async def add_tools(
        self, name: str, tools: Sequence[NewTool], *, actor: str, trusted: bool = False
    ) -> Sequence[AnyTool]:
        row = await self.editable(name)
        if row.kind != ServiceKind.REST:
            raise Invalid(t("tool.restOnly"))
        taken = {tool.name for tool in await self.repo.tools(row, include_removed=True)}
        maker = ToolMaker(row.name, self.repo.tool_model)
        rows = []
        for new in tools:
            rest_up.check_name(new.name)
            if not new.description.strip():
                raise Invalid(t("tool.descriptionRequired"))
            if new.name in taken:
                raise Conflict(t("tool.nameTaken", name=new.name))
            taken.add(new.name)
            tool = maker.rest(NewTool(new.name, new.description.strip(), new.effect, new.mapping))
            tool.service_uuid = row.uuid
            tool.status = "active" if trusted else tool.status
            rows.append(tool)
        self.session.add_all(rows)
        await self.session.flush()
        for tool in rows:
            self.audit(actor=actor, action="tool.create", target=f"{name}/{tool.name}")
        return rows

    async def edit_tool(
        self, name: str, tool_name: str, change: ToolChange, *, actor: str
    ) -> AnyTool:
        row = await self.editable(name)
        [tool] = await self.repo.tools_named(row, [tool_name])
        if row.kind == ServiceKind.MCP:
            raise Invalid(t("tool.proxyReadOnly"))
        self._redefine(row, tool, change)
        self.audit(actor=actor, action="tool.update", target=f"{name}/{tool_name}")
        return tool

    async def describe(
        self, name: str, about: str | None, scenes: Mapping[str, str], *, actor: str
    ) -> None:
        row = await self.editable(name)
        if about is not None:
            row.description, row.updated_by = about.strip(), actor
        if scenes:
            for tool in await self.repo.tools_named(row, list(scenes)):
                tool.scene = scenes[tool.name].strip()
        self.audit(
            actor=actor,
            action="service.describe",
            target=name,
            service=about is not None,
            tools=sorted(scenes),
        )

    def _redefine(self, row: AnyService, tool: AnyTool, change: ToolChange) -> None:
        if change.description is not None and not change.description.strip():
            raise Invalid(t("tool.descriptionEmpty"))
        described = (change.description or tool.description).strip()
        effect = EffectPolicy.judge(change.effect or tool.effect, tool.name)
        mapping, schema = tool.mapping, tool.input_schema
        if row.kind == ServiceKind.REST:
            mapping = rest_up.validate({**(tool.mapping or {}), **(change.mapping or {})})
            schema = schema_from_params(mapping["params"])
        d = define(row.name, tool.name, described, schema, annotations_for(effect))
        if d.digest != tool.digest:
            tool.previous = {
                "description": tool.description,
                "input_schema": tool.input_schema,
                "annotations": tool.annotations,
                "digest": tool.digest,
            }
            tool.changed_at = utcnow()
        tool.description, tool.input_schema, tool.annotations = d.description, schema, d.annotations
        tool.digest, tool.issues = d.digest, list(d.issues)
        tool.effect, tool.mapping = effect, mapping

    async def delete_tool(self, name: str, tool_name: str, *, actor: str) -> None:
        row = await self.editable(name)
        if row.kind == ServiceKind.MCP:
            raise Invalid(t("tool.proxyNoDelete"))
        [tool] = await self.repo.tools_named(row, [tool_name])
        await self.session.delete(tool)
        await self.session.flush()
        if not row.drafting:
            await self.events.tools_deleted(row, [tool_name])
        self.audit(actor=actor, action="tool.delete", target=f"{name}/{tool_name}")

    async def switch_tools(
        self, name: str, tools: Collection[str], *, active: bool, actor: str
    ) -> None:
        row = await self.editable(name)
        for tool in await self.repo.tools_named(row, list(dict.fromkeys(tools))):
            tool.status = "active" if active else "disabled"
        self.audit(
            actor=actor,
            action="tool.enable" if active else "tool.disable",
            target=name,
            tools=sorted(tools),
        )

    async def acknowledge(self, name: str) -> None:
        row = await self.editable(name)
        for tool in await self.repo.tools(row, include_removed=True):
            tool.news = None
