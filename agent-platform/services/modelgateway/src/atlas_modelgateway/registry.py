from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_base import joined
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .audit import AuditLog
from .db.models import GwAccount, GwModel, GwRoute, Visibility
from .errors import Conflict, Invalid, NotFound
from .i18n import t
from .notify import ConfigNotifier
from .perms import Grant, Permissions
from .provider import PROVIDERS
from .shared.kernel import ModelCaps, Price
from .shared.params import EFFORT_LEVELS, spec_problems
from .styles import StyleService

__all__ = ["MODEL_NAME_PATTERN", "ModelInput", "ModelRegistry", "RouteInput", "check_caps"]

logger = logging.getLogger(__name__)

MODEL_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


@dataclass(frozen=True)
class RouteInput:
    account_uuid: UUID
    upstream_model: str = ""
    priority: int = 1
    weight: int = 1
    param_style: str = ""


@dataclass(frozen=True)
class ModelInput:
    display_name: str
    visibility: Visibility = "private"
    description: str = ""
    caps: ModelCaps | None = None
    price: Price = field(default_factory=Price)
    enabled: bool = True
    routes: Sequence[RouteInput] = ()


class ModelRegistry:
    def __init__(self, session: AsyncSession, perms: Permissions) -> None:
        self.session = session
        self.perms = perms

    async def rows(self) -> list[GwModel]:
        return list(await self.session.scalars(select(GwModel).order_by(GwModel.name)))

    async def get(self, uuid: UUID) -> GwModel:
        row = await self.session.scalar(select(GwModel).where(GwModel.uuid == uuid))
        if row is None:
            raise NotFound(t("model.notFound"))
        return row

    async def by_name(self, name: str) -> GwModel | None:
        return await self.session.scalar(select(GwModel).where(GwModel.name == name))

    async def by_names(self) -> dict[str, GwModel]:
        return {m.name: m for m in await self.rows()}

    async def catalog(self) -> dict[str, Any]:
        from .market import MarketService

        out: dict[str, Any] = dict(await self.by_names())
        for view in await MarketService(self.session).views():
            out.setdefault(view.name, view)
        return out

    async def routes(self, model_uuids: Sequence[UUID] | None = None) -> dict[UUID, list[GwRoute]]:
        stmt = select(GwRoute).order_by(GwRoute.priority, GwRoute.created_at)
        if model_uuids is not None:
            stmt = stmt.where(GwRoute.model_uuid.in_(list(model_uuids)))
        out: dict[UUID, list[GwRoute]] = {}
        for r in await self.session.scalars(stmt):
            out.setdefault(r.model_uuid, []).append(r)
        return out

    async def accounts(self) -> dict[UUID, GwAccount]:
        return {a.uuid: a for a in await self.session.scalars(select(GwAccount))}

    async def create(
        self, name: str, data: ModelInput, *, grants: Sequence[Grant] = (), actor: str
    ) -> GwModel:
        name = name.strip()
        if not MODEL_NAME_PATTERN.match(name):
            raise Invalid(t("market.badName"))
        if await self.by_name(name) is not None:
            raise Conflict(t("model.nameTaken", name=name))
        from .market import MarketNames

        await MarketNames(self.session).check_tenant_name(name)
        self._check_basics(data)
        accounts = await self.accounts()
        caps = data.caps or ModelCaps()
        check_caps(caps, accounts={str(r.account_uuid) for r in data.routes})
        row = GwModel(
            name=name,
            display_name=(data.display_name or name)[:100],
            visibility=data.visibility,
            description=data.description,
            caps=caps.to_json(),
            price=data.price.to_json(),
            enabled=data.enabled,
            created_by=actor,
            updated_by=actor,
        )
        self.session.add(row)
        await self.session.flush()
        await self._set_routes(row, data.routes, accounts)
        await self.perms.register(row.name, row.display_name, actor)
        if grants:
            await self.perms.grant(row.name, actor, list(grants))
        AuditLog.record(
            self.session, actor=actor, action="model.create", target=f"model:{row.name}"
        )
        ConfigNotifier.mark(self.session, tenant=row.tenant_uuid, tenant_changed=True)
        return row

    async def update(self, row: GwModel, data: ModelInput, *, actor: str) -> bool:
        self._check_basics(data)
        accounts = await self.accounts()
        caps = data.caps or ModelCaps.from_json(row.caps)
        check_caps(caps, accounts={str(r.account_uuid) for r in data.routes})
        affects_keys = row.visibility != data.visibility or row.enabled != data.enabled
        renamed = row.display_name != (data.display_name or row.name)
        row.display_name = (data.display_name or row.name)[:100]
        row.visibility = data.visibility
        row.description = data.description
        row.caps = caps.to_json()
        row.price = data.price.to_json()
        row.enabled = data.enabled
        row.updated_by = actor
        await self._set_routes(row, data.routes, accounts)
        if renamed:
            await self.perms.rename(row.name, row.display_name)
        AuditLog.record(
            self.session, actor=actor, action="model.update", target=f"model:{row.name}"
        )
        ConfigNotifier.mark(self.session, tenant=row.tenant_uuid, tenant_changed=True)
        return affects_keys

    async def set_enabled(self, row: GwModel, enabled: bool, *, actor: str) -> None:
        row.enabled = enabled
        row.updated_by = actor
        AuditLog.record(
            self.session,
            actor=actor,
            action="model.enable" if enabled else "model.disable",
            target=f"model:{row.name}",
        )
        ConfigNotifier.mark(self.session, tenant=row.tenant_uuid, tenant_changed=True)

    async def delete(self, row: GwModel, *, actor: str) -> None:
        tenant_uuid = row.tenant_uuid
        await self.session.execute(delete(GwRoute).where(GwRoute.model_uuid == row.uuid))
        AuditLog.record(
            self.session, actor=actor, action="model.delete", target=f"model:{row.name}"
        )
        await self.session.delete(row)
        await self.session.flush()
        await self.perms.remove(row.name)
        ConfigNotifier.mark(self.session, tenant=tenant_uuid, tenant_changed=True)

    async def _set_routes(
        self, row: GwModel, routes: Sequence[RouteInput], accounts: dict[UUID, GwAccount]
    ) -> None:
        if not routes:
            raise Invalid(t("model.routeRequired"))
        seen: set[tuple[UUID, str]] = set()
        styles = await StyleService(self.session).codes()
        planned: list[tuple[RouteInput, str, str]] = []
        for r in routes:
            account = accounts.get(r.account_uuid)
            if account is None:
                raise Invalid(t("model.routeAccountMissing"))
            upstream = (r.upstream_model or row.name).strip()
            if (r.account_uuid, upstream) in seen:
                raise Invalid(
                    t(
                        "model.routeTwice",
                        account=account.name,
                        model=upstream,
                    )
                )
            seen.add((r.account_uuid, upstream))
            if r.weight < 1 or r.priority < 0:
                raise Invalid(t("model.badWeight"))
            style = r.param_style.strip() or default_style(account.provider)
            if style not in styles:
                raise Invalid(
                    t(
                        "model.routeStyleMissing",
                        account=account.name,
                        model=upstream,
                        style=style,
                    )
                )
            planned.append((r, upstream, style))
        await self.session.execute(delete(GwRoute).where(GwRoute.model_uuid == row.uuid))
        for r, upstream, style in planned:
            self.session.add(
                GwRoute(
                    model_uuid=row.uuid,
                    account_uuid=r.account_uuid,
                    upstream_model=upstream[:200],
                    priority=r.priority,
                    weight=r.weight,
                    param_style=style,
                )
            )
        await self.session.flush()

    @staticmethod
    def _check_basics(data: ModelInput) -> None:
        if data.visibility not in ("public", "private"):
            raise Invalid(t("model.badVisibility"))
        prices = [data.price.input, data.price.cache_hit, data.price.output]
        if data.price.cache_write is not None:
            prices.append(data.price.cache_write)
        if any(p < 0 for p in prices):
            raise Invalid(t("model.priceNegative"))


def default_style(provider: str) -> str:
    spec = PROVIDERS.get(provider)
    return spec.param_style if spec is not None else "standard"


def check_caps(caps: ModelCaps, *, accounts: set[str] | None = None) -> None:
    problems: list[str] = []
    if not caps.interfaces:
        problems.append(t("model.interfaceRequired"))
    problems.extend(spec_problems(caps.params))
    if caps.off_max_effort is not None and caps.off_max_effort not in EFFORT_LEVELS:
        problems.append(t("model.badOffEffort", options=list(EFFORT_LEVELS)))
    if accounts is not None:
        for p in caps.params:
            stray = [a for a in p.accounts if a not in accounts]
            if stray:
                problems.append(t("model.paramAccountMissing", name=p.key))
    if problems:
        raise Invalid(joined(problems))
