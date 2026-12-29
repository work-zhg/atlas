from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..structure import FlowStructure
from .models import Category, MarketCopy, MarketTemplate, MarketVersion
from .repository import MarketRepository

__all__ = ["MarketPackage", "MarketService"]


@dataclass(frozen=True)
class MarketPackage:
    template_uuid: UUID
    version: int
    name: str
    description: str
    structure: dict[str, Any]


class MarketService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = MarketRepository(session)

    async def get(self, template_uuid: UUID) -> MarketTemplate:
        template = await self.repo.get(template_uuid)
        if template is None:
            raise NotFound("MARKET_TEMPLATE_NOT_FOUND", t("market.missing"))
        return template

    async def listing(
        self, category: str | None = None, *, maintainer: bool = False
    ) -> list[MarketTemplate]:
        return await self.repo.listed(category, everything=maintainer)

    async def latest(self, template: MarketTemplate) -> MarketVersion | None:
        if template.latest_version == 0:
            return None
        return await self.repo.version(template.uuid, template.latest_version)

    async def detail(
        self, template_uuid: UUID, *, maintainer: bool = False
    ) -> tuple[MarketTemplate, MarketVersion | None]:
        template = await self.get(template_uuid)
        if template.status != "listed" and not maintainer:
            raise NotFound("MARKET_TEMPLATE_NOT_FOUND", t("market.missing"))
        return template, await self.latest(template)

    async def create(self, name: str, category: str, *, actor: UUID) -> MarketTemplate:
        name = (name or "").strip()
        if not name or len(name) > 64:
            raise Invalid("VALIDATION_FAILED", t("market.badName"))
        if await self.repo.by_name(name):
            raise Conflict("NAME_CONFLICT", t("market.nameTaken"))
        template = MarketTemplate(
            name=name,
            category=Category.parse(category),
            description="",
            draft=FlowStructure.blank().raw,
            created_by=actor,
            updated_by=actor,
        )
        self.repo.add(template)
        await self.repo.flush()
        return template

    async def save_draft(
        self,
        template_uuid: UUID,
        draft: dict[str, Any] | None,
        meta: dict[str, Any],
        *,
        actor: UUID,
    ) -> MarketTemplate:
        template = await self.get(template_uuid)
        if draft is not None:
            template.draft = FlowStructure.normalized(draft).raw
        for key in ("description", "who", "icon", "color"):
            if key in meta:
                setattr(template, key, meta[key] if key == "description" else (meta[key] or None))
        if "category" in meta:
            template.category = Category.parse(meta["category"])
        if "name" in meta and meta["name"] != template.name:
            name = (meta["name"] or "").strip()
            if not name or len(name) > 64:
                raise Invalid("VALIDATION_FAILED", t("market.badName"))
            if await self.repo.by_name(name, exclude=template.uuid):
                raise Conflict("NAME_CONFLICT", t("market.nameTaken"))
            template.name = name
        template.version += 1
        template.updated_by = actor
        await self.repo.flush()
        return template

    async def publish(self, template_uuid: UUID, note: str | None, *, actor: UUID) -> MarketVersion:
        template = await self.get(template_uuid)
        errors, _ = FlowStructure(template.draft).validate()
        if errors:
            raise Invalid("TEMPLATE_INVALID", t("template.hasErrors"), errors=errors)
        template.latest_version += 1
        v = MarketVersion(
            market_template_uuid=template.uuid,
            version=template.latest_version,
            structure=template.draft,
            note=(note or "").strip()[:500] or None,
            published_by=actor,
        )
        self.repo.add(v)
        if template.status == "draft":
            template.status = "listed"
        template.updated_by = actor
        await self.repo.flush()
        return v

    async def set_listed(self, template_uuid: UUID, on: bool, *, actor: UUID) -> MarketTemplate:
        template = await self.get(template_uuid)
        if template.latest_version == 0:
            raise Conflict("NOT_PUBLISHED", t("market.neverPublished"))
        template.status = "listed" if on else "unlisted"
        template.updated_by = actor
        await self.repo.flush()
        return template

    async def stats(self, template_uuids: Collection[UUID]) -> dict[UUID, tuple[int, int]]:
        return await self.repo.count_copies(template_uuids)

    async def export(self, template_uuid: UUID) -> MarketPackage:
        template = await self.get(template_uuid)
        if template.status != "listed":
            raise Conflict("MARKET_TEMPLATE_UNLISTED", t("market.delisted"))
        v = await self.latest(template)
        assert v is not None
        return MarketPackage(
            template.uuid, v.version, template.name, template.description, v.structure
        )

    async def record_copy(
        self, pkg: MarketPackage, *, tenant: UUID, team: UUID, actor: UUID
    ) -> None:
        self.repo.add_copy(
            MarketCopy(
                market_template_uuid=pkg.template_uuid,
                version=pkg.version,
                tenant_uuid=tenant,
                team_uuid=team,
                copied_by=actor,
            )
        )
