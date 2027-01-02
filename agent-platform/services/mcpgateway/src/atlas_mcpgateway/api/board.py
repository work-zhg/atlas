from __future__ import annotations

from collections.abc import Collection, Sequence
from uuid import UUID

from ..access.authorization import Authorization, Operator
from ..access.key_access import KeyAccess
from ..access.service_scope import ServiceScopes
from ..catalog.service import ServiceCatalog
from ..db.models import AnyService, AnyTool, ApiKey
from ..errors import NotFound, Unavailable
from ..i18n import t
from ..keys.service import ApiKeys
from .schemas import ScopeOut, ServiceDetailOut, ServiceOut
from .views import my_access, scope_out, service_detail, service_out

__all__ = ["ServiceBoard", "uid_of"]


def uid_of(operator: Operator) -> UUID | None:
    try:
        return UUID(operator.uid)
    except ValueError:
        return None


class ServiceBoard:
    def __init__(
        self,
        operator: Operator,
        catalog: ServiceCatalog,
        authz: Authorization,
        keys: ApiKeys,
        scopes: ServiceScopes,
    ) -> None:
        self._operator = operator
        self._catalog = catalog
        self._authz = authz
        self._keys = keys
        self._scopes = scopes

    async def every(self) -> list[ServiceOut]:
        self._operator = await self._authz.with_ownership(self._operator)
        services = await self._catalog.list(drafts=self._operator.can_manage)
        services += await self._catalog.platform_services()
        return [out for out, _ in await self._described([s for s in services if self._sees(s)])]

    async def one(self, name: str) -> ServiceDetailOut:
        self._operator = await self._authz.with_ownership(self._operator)
        svc = await self._catalog.get(name)
        if not self._sees(svc):
            raise NotFound(t("service.missing", name=name), service=name)
        [(out, tools)] = await self._described([svc])
        return service_detail(out, svc, tools, can_manage=self._operator.can_manage)

    async def scope(self, name: str) -> ScopeOut:
        svc = await self._catalog.editable(name)
        if svc.drafting or not self._operator.can_manage:
            await self._scopes.require_editor(self._operator, svc)
        self._operator = await self._authz.with_ownership(self._operator)
        granted = await self._authz.on([svc])
        scope = (await self._scopes.every([svc], granted))[name]
        return scope_out(
            scope, granted.get(name), can_edit=svc.drafting or self._operator.can_assign(name)
        )

    def _sees(self, svc: AnyService) -> bool:
        if svc.status == "enabled" or self._operator.can_manage:
            return True
        return svc.status == "disabled" and self._operator.can_assign(svc.name)

    async def _described(
        self, services: Sequence[AnyService]
    ) -> list[tuple[ServiceOut, list[AnyTool]]]:
        tools = await self._catalog.tools_of(services, include_removed=True)
        granted = await self._authz.on(services)
        scopes = await self._scopes.every(services, granted)
        access = await self._my_access()
        out = []
        for svc in services:
            owner = not svc.platform and self._operator.can_assign(svc.name)
            shown = service_out(
                svc,
                tools[svc.uuid],
                scope=scopes[svc.name],
                access=granted.get(svc.name),
                my=my_access(svc, owner=owner, access=access),
                manages=self._operator.can_manage or owner,
            )
            out.append((shown, tools[svc.uuid]))
        return out

    async def _my_access(self) -> KeyAccess | None:
        uid = uid_of(self._operator)
        key = await self._keys.user_key(uid) if uid is not None else None
        if key is None:
            return None
        return (await self._accesses([key])).get(key.uuid)

    async def _accesses(self, keys: Collection[ApiKey]) -> dict[UUID, KeyAccess]:
        try:
            return await self._authz.accesses(keys)
        except Unavailable:
            return await self._authz.accesses([k for k in keys if k.moved])
