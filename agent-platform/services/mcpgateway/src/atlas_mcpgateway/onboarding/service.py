from __future__ import annotations

from dataclasses import replace
from itertools import islice

from atlas_base import utcnow
from sqlalchemy.exc import IntegrityError

from ..access.service_scope import ServiceScopes
from ..catalog.failures import connect_failed
from ..catalog.health import ServiceHealth
from ..catalog.service import NewService, ServiceCatalog
from ..catalog.tools import ToolMaker
from ..db.models import AnyService, McpService
from ..errors import Conflict, Invalid
from ..i18n import t
from ..params import DISCOVERY_TIMEOUT_S, gateway_config
from ..upstream import DiscoveryFailed
from ..upstream.credentials import UpstreamCredential
from ..upstream.kinds import ServiceKind
from .detect import Detected, Detector, Where, candidate_names

__all__ = ["Onboarding"]

_NAMES_TRIED = 20
_ADDS_TRIED = 5
_ABOUT_MAX = 500


class Onboarding:
    def __init__(self, catalog: ServiceCatalog, scopes: ServiceScopes) -> None:
        self._catalog = catalog
        self._scopes = scopes

    async def start(
        self, where: Where, credential: UpstreamCredential | None, *, actor: str
    ) -> AnyService:
        detected = await self._detect(where, credential)
        # 逐个：标识被同时接入的人先用了，才换下一个
        for _ in range(_ADDS_TRIED):
            name = await self._free_name(detected)
            try:
                async with self._catalog.session.begin_nested():
                    return await self._draft(name, detected, actor)
            except IntegrityError:
                continue
        raise Conflict(t("service.exists", name=name), code="SERVICE_EXISTS")

    async def _draft(self, name: str, detected: Detected, actor: str) -> AnyService:
        spec, found = detected.spec, detected.found
        if detected.skipped:
            spec = replace(spec, connection={**spec.connection, "skipped": detected.skipped})
        new = NewService(
            name=name,
            display_name=(found.title or name)[:100],
            description=found.about.strip()[:_ABOUT_MAX],
            spec=spec,
            found=found,
            status="draft",
        )
        tools = ToolMaker(name, self._catalog.repo.tool_model).every(found)
        return await self._catalog.add(new, tools, actor=actor)

    async def enable(self, name: str, *, actor: str) -> AnyService:
        row = await self._catalog.editable(name)
        if not isinstance(row, McpService) or not row.drafting:
            return await self._catalog.set_enabled(name, True, actor=actor)
        if not any(tool.callable() for tool in await self._catalog.tools(row)):
            raise Invalid(t("service.noToolEnabled"))
        scope = await self._scopes.read(row)
        if scope.empty:
            raise Invalid(t("service.noScope"))
        row.status, row.updated_by = "enabled", actor
        owners = list(dict.fromkeys([row.created_by, actor]))
        await self._catalog.events.service_registered(row, owners)
        await self._scopes.adopt(row, scope, operator=actor)
        self._catalog.audit(actor=actor, action="service.enable", target=row.name)
        return row

    async def discard(self, name: str, *, actor: str) -> None:
        row = await self._catalog.editable(name)
        if not row.drafting:
            raise Conflict(t("service.notDraft"))
        await self._catalog.repo.remove(row)
        self._catalog.audit(actor=actor, action="service.discard", target=name)

    async def swap_credential(
        self, name: str, credential: UpstreamCredential, *, actor: str
    ) -> AnyService:
        row = await self._catalog.editable(name)
        await self._detect(_where(row), credential)
        secret = credential.secret
        row.credential = dict(credential.fields)
        row.credential_secret_kms = await self._catalog.upstream.seal(secret) if secret else None
        row.credential_secret, row.credential_tail = None, secret[-4:] if secret else ""
        self._connected(row, actor)
        self._catalog.audit(
            actor=actor, action="service.credential", target=name, type=credential.type
        )
        return row

    async def move(self, name: str, where: Where, *, actor: str) -> AnyService:
        row = await self._catalog.editable(name)
        if where.kind != row.kind:
            raise Invalid(t("service.kindFixed"))
        known = await self._catalog.upstream.unseal(row.upstream_spec())
        detected = await self._detect(where, known.credential)
        row.connection = {**detected.spec.connection, "services": detected.found.services}
        row.descriptor = detected.found.descriptor
        self._connected(row, actor)
        self._catalog.audit(
            actor=actor, action="service.connection", target=name, connection=row.connection
        )
        return row

    def _connected(self, row: AnyService, actor: str) -> None:
        row.updated_by, row.updated_at = actor, utcnow()
        row.fetch_problem = None
        ServiceHealth.recovered(row)

    async def _detect(self, where: Where, credential: UpstreamCredential | None) -> Detected:
        timeout = await gateway_config().get(DISCOVERY_TIMEOUT_S)
        try:
            return await Detector(self._catalog.upstream, timeout_s=timeout).find(where, credential)
        except DiscoveryFailed as exc:
            raise connect_failed(exc, where.address or where.base_url) from exc

    async def _free_name(self, detected: Detected) -> str:
        tried = list(islice(candidate_names(detected), _NAMES_TRIED))
        taken = await self._catalog.repo.named(tried, drafts=True)
        for name in tried:
            if name not in taken:
                return name
        raise Conflict(t("service.exists", name=tried[0]), code="SERVICE_EXISTS")


def _where(row: AnyService) -> Where:
    conn = row.connection
    kind = ServiceKind(row.kind)
    match kind:
        case ServiceKind.MCP:
            return Where(kind, conn["url"])
        case ServiceKind.REST:
            return Where(kind, conn.get("spec_url") or "", conn["base_url"])
        case ServiceKind.GRPC:
            by_file = conn.get("discovery") == "descriptor"
            return Where(kind, conn["address"], file=row.descriptor if by_file else None)
